# -*- coding: utf-8 -*-
"""写动作 Mixin：全量建户/幂等对齐/密码初始化（单事务 + 提交前回读）。

215 Day5 拆分自 jhemr_identity_adapter（方法体零改动搬运）。
"""

from __future__ import annotations

from ..identity_password import compute_password_fields, get_shanghai_date_str
from .constants import (
    CONTROL_MODE_DEFAULTS,
    ROLE_GROUP_MAP,
    SUBLOGIN_DEFAULTS,
    SUBSIGN_DEFAULTS,
    TEMPLATE_VERSION,
)
from .errors import JhemrIdentityError
from .helpers import _way_csv


class WriteActionsMixin:
    def create_user_full(
        self,
        emp_no: str,
        display_name: str,
        classification: str,
        primary_dept: str,
        additional_depts: list[str],
        date_str: str | None = None,
        job_title: str | None = None,
    ) -> dict:
        """Create a complete JHEMR user in ONE transaction across 6 tables.

        Tables: users, user_dept, jhauth_user_vs_role_group,
                users_control_mode, users_sublogin, users_subsign.
        Plus password initialization (user_pwd_sm via SM4).

        Any failure rolls back the ENTIRE transaction. No half-accounts.
        Pre-commit read-back verifies all inserts before COMMIT.

        Fail-closed: account creation REQUIRES password initialization to be
        enabled and a resolvable password secret (plan 107 §5.1/§5.2 — an
        account without a valid password is a half-account). Column names and
        nullability verified against the live schema on 2026-08-03:
        users.user_dept exists; users_sublogin/users_subsign only have
        last_modify_time (no last_modify_date / last_modify_user_id);
        users_control_mode has both. LAST_MODIFY_* uses the target DB server
        time (CURRENT_TIMESTAMP) per plan 107 §2.1.
        """
        from ..identity_password import compute_password_fields, get_shanghai_date_str

        classification_key = (classification or "").strip().lower()
        if classification_key not in ROLE_GROUP_MAP:
            raise JhemrIdentityError(f"unsupported classification '{classification}'")

        role_group_code = ROLE_GROUP_MAP[classification_key]
        emp_no = str(emp_no).strip()
        if not emp_no:
            raise JhemrIdentityError("emp_no must not be empty")
        if not primary_dept or not str(primary_dept).strip():
            raise JhemrIdentityError("primary_dept must not be empty")
        primary_dept = str(primary_dept).strip()

        if not self.password_write_enabled:
            raise JhemrIdentityError(
                "password write is disabled (APP_IDENTITY_JHEMR_PASSWORD_WRITE_ENABLED=false); "
                "account creation requires password initialization in the same transaction"
            )
        if not self.password_secret_ref:
            raise JhemrIdentityError("password_secret_ref is required for account creation")

        if self.user_exists(emp_no):
            return {"status": "already_exists", "actions": [], "note": "User already exists"}

        if date_str is None:
            date_str = get_shanghai_date_str()

        all_depts = [primary_dept] + [d for d in additional_depts if d != primary_dept]
        password_fields = compute_password_fields(emp_no, self.password_secret_ref, date_str)

        conn = self._ensure_conn()
        actions: list[dict] = []
        try:
            # 1. INSERT users（显式列白名单；user_dept=HIS 主科室，107 §5.4）
            self._execute_write(
                "INSERT INTO jhemr.users "
                "(db_user, user_id, user_login_name, user_name, user_dept, account_status, "
                "user_type, hospital_no, is_sm, user_pwd_sm, education_title, pwd_modify_time, create_date, start_date) "
                "VALUES (%s, %s, %s, %s, %s, 0, 0, %s, %s, %s, %s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
                (emp_no, emp_no, emp_no, display_name, primary_dept, self.hospital_no,
                 int(password_fields.get("is_sm", "2")),
                 password_fields.get("user_pwd_sm", ""), job_title or None),
            )
            actions.append({"action": "insert", "table": "users", "target_key": emp_no})

            user_id = emp_no

            # 2. INSERT user_dept (primary=default, others not)
            for idx, dept_code in enumerate(all_depts):
                default_flag = 1 if idx == 0 else 0
                self._execute_write(
                    "INSERT INTO jhemr.user_dept "
                    "(user_id, user_dept, hospital_no, default_dept_flag, state, synchro_flag, start_date) "
                    "VALUES (%s, %s, %s, %s, 0, 1, CURRENT_TIMESTAMP)",
                    (user_id, dept_code, self.hospital_no, default_flag),
                )
                actions.append({"action": "insert", "table": "user_dept", "target_key": f"{user_id}:{dept_code}"})

            # 3. INSERT jhauth_user_vs_role_group
            self._execute_write(
                "INSERT INTO jhemr.jhauth_user_vs_role_group "
                "(user_id, role_group_id, hospital_no) VALUES (%s, %s, %s)",
                (user_id, role_group_code, self.hospital_no),
            )
            actions.append({"action": "insert", "table": "jhauth_user_vs_role_group", "target_key": f"{user_id}:{role_group_code}"})

            # 4. INSERT users_control_mode
            self._execute_write(
                "INSERT INTO jhemr.users_control_mode "
                "(user_id, hospital_no, in_sign_way, login_way, in_pic_mode, "
                "sign_box, default_loginway, double_login, "
                "last_modify_date, last_modify_user_id) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP, %s)",
                (user_id, self.hospital_no,
                 CONTROL_MODE_DEFAULTS["in_sign_way"],
                 CONTROL_MODE_DEFAULTS["login_way"],
                 CONTROL_MODE_DEFAULTS["in_pic_mode"],
                 CONTROL_MODE_DEFAULTS["sign_box"],
                 CONTROL_MODE_DEFAULTS["default_loginway"],
                 CONTROL_MODE_DEFAULTS["double_login"],
                 self.sync_operator_id),
            )
            actions.append({"action": "insert", "table": "users_control_mode", "target_key": user_id})

            # 5. INSERT users_sublogin (3 rows; live schema: only last_modify_time)
            for sub in SUBLOGIN_DEFAULTS:
                self._execute_write(
                    "INSERT INTO jhemr.users_sublogin "
                    "(user_id, hospital_no, file_visit_type, login_way, last_modify_time) "
                    "VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP)",
                    (user_id, self.hospital_no, sub["file_visit_type"], sub["login_way"]),
                )
            actions.append({"action": "insert", "table": "users_sublogin", "target_key": user_id, "rows": len(SUBLOGIN_DEFAULTS)})

            # 6. INSERT users_subsign (3 rows, exactly one default_flag=1)
            for sub in SUBSIGN_DEFAULTS:
                self._execute_write(
                    "INSERT INTO jhemr.users_subsign "
                    "(user_id, hospital_no, file_visit_type, sign_way, picmode, "
                    "default_flag, last_modify_time) "
                    "VALUES (%s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)",
                    (user_id, self.hospital_no, sub["file_visit_type"], sub["sign_way"],
                     sub["picmode"], sub["default_flag"]),
                )
            actions.append({"action": "insert", "table": "users_subsign", "target_key": user_id, "rows": len(SUBSIGN_DEFAULTS)})

            # Pre-commit read-back verification
            self._verify_creation(user_id, role_group_code, all_depts)

            conn.commit()
        except Exception as exc:
            try:
                conn.rollback()
            except Exception:
                pass
            return {
                "status": "failed",
                "actions": actions,
                "error": f"{type(exc).__name__}: {str(exc)[:300]}",
                "rolled_back": True,
            }

        return {
            "status": "success",
            "actions": actions,
            "user_id": emp_no,
            "role_group": role_group_code,
            "dept_count": len(all_depts),
            "template_version": TEMPLATE_VERSION,
            "password_initialized": bool(password_fields),
            "pwd_set_date": date_str,
        }

    def _verify_creation(self, user_id: str, role_group_code: str, expected_depts: list[str]) -> None:
        """Pre-commit read-back: verify all 6 tables have correct data."""
        user = self._fetch_one(
            "SELECT db_user, account_status FROM jhemr.users WHERE user_id = %s AND hospital_no = %s",
            (user_id, self.hospital_no),
        )
        if user is None:
            raise JhemrIdentityError("read-back failed: users row not found after insert")
        if user["account_status"] not in ("0", 0):
            raise JhemrIdentityError(f"read-back failed: account_status={user['account_status']}")

        rg = self._fetch_one(
            "SELECT role_group_id FROM jhemr.jhauth_user_vs_role_group "
            "WHERE user_id = %s AND role_group_id = %s AND hospital_no = %s",
            (user_id, role_group_code, self.hospital_no),
        )
        if rg is None:
            raise JhemrIdentityError(f"read-back failed: role group {role_group_code} not found")

        depts = self._fetch_all(
            "SELECT user_dept, default_dept_flag FROM jhemr.user_dept WHERE user_id = %s AND hospital_no = %s",
            (user_id, self.hospital_no),
        )
        dept_set = {str(d["user_dept"]) for d in depts}
        missing = [d for d in expected_depts if d not in dept_set]
        if missing:
            raise JhemrIdentityError(f"read-back failed: missing depts {missing}")
        default_count = sum(1 for d in depts if str(d.get("default_dept_flag")) == "1")
        if default_count != 1:
            raise JhemrIdentityError(f"read-back failed: default_dept_flag count={default_count}")

        cm = self._fetch_one(
            "SELECT user_id FROM jhemr.users_control_mode WHERE user_id = %s AND hospital_no = %s",
            (user_id, self.hospital_no),
        )
        if cm is None:
            raise JhemrIdentityError("read-back failed: users_control_mode not found")

        sl = self._fetch_all(
            "SELECT login_way FROM jhemr.users_sublogin WHERE user_id = %s AND hospital_no = %s",
            (user_id, self.hospital_no),
        )
        if len(sl) < len(SUBLOGIN_DEFAULTS):
            raise JhemrIdentityError(f"read-back failed: sublogin count={len(sl)}")

        ss = self._fetch_all(
            "SELECT sign_way, default_flag FROM jhemr.users_subsign WHERE user_id = %s AND hospital_no = %s",
            (user_id, self.hospital_no),
        )
        if len(ss) < len(SUBSIGN_DEFAULTS):
            raise JhemrIdentityError(f"read-back failed: subsign count={len(ss)}")
        default_signs = sum(1 for s in ss if str(s.get("default_flag")) == "1")
        if default_signs != 1:
            raise JhemrIdentityError(f"read-back failed: subsign default count={default_signs}")

    def _fill_sign_gaps_for_logins(self, user_id: str, actions: list[dict]) -> int:
        """Insert sign_way rows that exist as login_way but not as sign_way.

        Never deletes, never changes an existing default_flag. Used so nightly
        align stays consistent with a working 0/2/4 pair (003534) without
        re-breaking manual 2/4/8 configs by inserting sign_way=0 as default=1.
        """
        logins = {
            str(row.get("login_way"))
            for row in self._fetch_all(
                "SELECT login_way FROM jhemr.users_sublogin "
                "WHERE user_id = %s AND hospital_no = %s AND file_visit_type = '2'",
                (user_id, self.hospital_no),
            )
            if row.get("login_way") is not None
        }
        signs = {
            str(row.get("sign_way"))
            for row in self._fetch_all(
                "SELECT sign_way FROM jhemr.users_subsign "
                "WHERE user_id = %s AND hospital_no = %s AND file_visit_type = '2'",
                (user_id, self.hospital_no),
            )
            if row.get("sign_way") is not None
        }
        inserted = 0
        for way in sorted(logins - signs, key=lambda item: int(item) if str(item).isdigit() else 99):
            self._execute_write(
                "INSERT INTO jhemr.users_subsign "
                "(user_id, hospital_no, file_visit_type, sign_way, picmode, "
                "default_flag, last_modify_time) "
                "VALUES (%s, %s, '2', %s, '2', '0', CURRENT_TIMESTAMP)",
                (user_id, self.hospital_no, way),
            )
            actions.append({
                "action": "insert_sign_for_login_gap",
                "table": "users_subsign",
                "sign_way": way,
            })
            inserted += 1
            signs.add(way)
        if logins or signs:
            self._refresh_control_mode_way_lists(user_id, logins, signs, actions)
        return inserted

    def _refresh_control_mode_way_lists(
        self,
        user_id: str,
        login_ways: set[str],
        sign_ways: set[str],
        actions: list[dict],
    ) -> None:
        login_csv = _way_csv(login_ways)
        sign_csv = _way_csv(sign_ways)
        pic_csv = ",".join(["2"] * len(sign_ways)) if sign_ways else CONTROL_MODE_DEFAULTS["in_pic_mode"]
        row = self._fetch_one(
            "SELECT in_sign_way, login_way, in_pic_mode FROM jhemr.users_control_mode "
            "WHERE user_id = %s AND hospital_no = %s",
            (user_id, self.hospital_no),
        )
        if row is None:
            return
        if (
            str(row.get("in_sign_way") or "") == sign_csv
            and str(row.get("login_way") or "") == login_csv
            and str(row.get("in_pic_mode") or "") == pic_csv
        ):
            return
        self._execute_write(
            "UPDATE jhemr.users_control_mode "
            "SET in_sign_way = %s, login_way = %s, in_pic_mode = %s, "
            "last_modify_date = CURRENT_TIMESTAMP, last_modify_user_id = %s "
            "WHERE user_id = %s AND hospital_no = %s",
            (sign_csv, login_csv, pic_csv, self.sync_operator_id, user_id, self.hospital_no),
        )
        actions.append({
            "action": "refresh_control_mode_ways",
            "table": "users_control_mode",
            "in_sign_way": sign_csv,
            "login_way": login_csv,
        })

    def align_existing_user(
        self,
        emp_no: str,
        classification: str,
        dept_codes: list[str],
        role_group_code: str,
        job_title: str | None = None,
    ) -> dict:
        """Idempotently align an existing user and overwrite a changed HIS title."""
        classification_key, role_group_code, dept_codes = self._normalize_inputs(
            classification, dept_codes, role_group_code
        )
        user = self._fetch_user(emp_no)
        if user is None:
            raise JhemrIdentityError(f"user {emp_no} not found; creation required separately")
        user_id = user["user_id"]

        conn = self._ensure_conn()
        actions: list[dict] = []
        try:
            normalized_title = str(job_title or "").strip()
            current_title = str(user.get("education_title") or "").strip()
            if normalized_title and normalized_title != current_title:
                affected = self._execute_write(
                    "UPDATE jhemr.users SET education_title = %s "
                    "WHERE user_id = %s AND hospital_no = %s",
                    (normalized_title, user_id, self.hospital_no),
                )
                if affected != 1:
                    raise JhemrIdentityError(
                        f"education_title update affected {affected} rows; expected 1"
                    )
                verified_title = self._fetch_one(
                    "SELECT education_title FROM jhemr.users "
                    "WHERE user_id = %s AND hospital_no = %s",
                    (user_id, self.hospital_no),
                )
                if not verified_title or str(verified_title.get("education_title") or "").strip() != normalized_title:
                    raise JhemrIdentityError("education_title read-back mismatch")
                actions.append({"action": "overwrite_education_title", "table": "users"})
            existing_rg = self._fetch_one(
                "SELECT role_group_id FROM jhemr.jhauth_user_vs_role_group "
                "WHERE user_id = %s AND role_group_id = %s AND hospital_no = %s",
                (user_id, role_group_code, self.hospital_no),
            )
            if existing_rg is None:
                self._execute_write(
                    "INSERT INTO jhemr.jhauth_user_vs_role_group "
                    "(user_id, role_group_id, hospital_no) VALUES (%s, %s, %s)",
                    (user_id, role_group_code, self.hospital_no),
                )
                actions.append({"action": "insert", "table": "jhauth_user_vs_role_group", "role_group_code": role_group_code})
            else:
                actions.append({"action": "skip_exists", "table": "jhauth_user_vs_role_group"})

            existing_depts = self._existing_dept_codes(user_id)
            for dept_code in dept_codes:
                if dept_code in existing_depts:
                    actions.append({"action": "skip_exists", "table": "user_dept", "dept_code": dept_code})
                    continue
                self._execute_write(
                    "INSERT INTO jhemr.user_dept (user_id, user_dept, hospital_no, default_dept_flag, state, synchro_flag) "
                    "VALUES (%s, %s, %s, 0, 0, 1)",
                    (user_id, dept_code, self.hospital_no),
                )
                actions.append({"action": "insert", "table": "user_dept", "dept_code": dept_code})

            existing_cm = self._fetch_one(
                "SELECT user_id FROM jhemr.users_control_mode WHERE user_id = %s AND hospital_no = %s",
                (user_id, self.hospital_no),
            )
            if existing_cm is None:
                self._execute_write(
                    "INSERT INTO jhemr.users_control_mode "
                    "(user_id, hospital_no, in_sign_way, login_way, in_pic_mode, "
                    "sign_box, default_loginway, double_login, "
                    "last_modify_date, last_modify_user_id) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP, %s)",
                    (user_id, self.hospital_no,
                     CONTROL_MODE_DEFAULTS["in_sign_way"],
                     CONTROL_MODE_DEFAULTS["login_way"],
                     CONTROL_MODE_DEFAULTS["in_pic_mode"],
                     CONTROL_MODE_DEFAULTS["sign_box"],
                     CONTROL_MODE_DEFAULTS["default_loginway"],
                     CONTROL_MODE_DEFAULTS["double_login"],
                     self.sync_operator_id),
                )
                actions.append({"action": "insert", "table": "users_control_mode"})
            else:
                actions.append({"action": "skip_exists", "table": "users_control_mode"})

            # 2026-09-05（003531 事故治本）：登录/签名方式已有任意行 = 人工或既有
            # 系统配置过，整体跳过模板补缺。此前按 0/2/4 模板补缺曾给人工配置的
            # 2/4/8 用户后插 sign_way=0(default=1)，造成双默认与 control_mode/
            # subsign 漂移，EMR 报「必须设置两种以上的签名模式」。仅完全没有
            # 方式行时才落模板。
            existing_sl = self._fetch_all(
                "SELECT login_way FROM jhemr.users_sublogin WHERE user_id = %s AND hospital_no = %s AND file_visit_type = '2'",
                (user_id, self.hospital_no),
            )
            if existing_sl:
                actions.append({"action": "skip_configured", "table": "users_sublogin", "rows": len(existing_sl)})
            else:
                for sub in SUBLOGIN_DEFAULTS:
                    self._execute_write(
                        "INSERT INTO jhemr.users_sublogin "
                        "(user_id, hospital_no, file_visit_type, login_way, last_modify_time) "
                        "VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP)",
                        (user_id, self.hospital_no, sub["file_visit_type"], sub["login_way"]),
                    )
                    actions.append({"action": "insert", "table": "users_sublogin", "login_way": sub["login_way"]})

            existing_ss = self._fetch_all(
                "SELECT sign_way FROM jhemr.users_subsign WHERE user_id = %s AND hospital_no = %s AND file_visit_type = '2'",
                (user_id, self.hospital_no),
            )
            if existing_ss:
                actions.append({"action": "skip_configured", "table": "users_subsign", "rows": len(existing_ss)})
            else:
                for sub in SUBSIGN_DEFAULTS:
                    self._execute_write(
                        "INSERT INTO jhemr.users_subsign "
                        "(user_id, hospital_no, file_visit_type, sign_way, picmode, "
                        "default_flag, last_modify_time) "
                        "VALUES (%s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)",
                        (user_id, self.hospital_no, sub["file_visit_type"], sub["sign_way"],
                         sub["picmode"], sub["default_flag"]),
                    )
                    actions.append({"action": "insert", "table": "users_subsign", "sign_way": sub["sign_way"]})

            # 003531 对照 003534：已配置用户不套 0/2/4 模板（防双默认），
            # 但登录方式有、签名方式没有的缺口要补上（default=0，不改原默认）。
            self._fill_sign_gaps_for_logins(user_id, actions)

            verify_rg = self._fetch_one(
                "SELECT role_group_id FROM jhemr.jhauth_user_vs_role_group "
                "WHERE user_id = %s AND role_group_id = %s AND hospital_no = %s",
                (user_id, role_group_code, self.hospital_no),
            )
            if verify_rg is None:
                raise JhemrIdentityError("read-back failed: role group not present after align")

            conn.commit()
        except Exception as exc:
            try:
                conn.rollback()
            except Exception:
                pass
            return {"status": "failed", "actions": actions, "error": f"{type(exc).__name__}: {str(exc)[:300]}", "rolled_back": True}

        return {"status": "success", "actions": actions}

    def reset_existing_password(self, emp_no: str, date_str: str | None = None) -> dict:
        """Initialize an existing account password through the controlled SM4 path."""
        emp_no = str(emp_no or "").strip()
        if not emp_no:
            raise JhemrIdentityError("emp_no must not be empty")
        if not self.password_write_enabled:
            raise JhemrIdentityError(
                "password write is disabled (APP_IDENTITY_JHEMR_PASSWORD_WRITE_ENABLED=false)"
            )
        if not self.password_secret_ref:
            raise JhemrIdentityError("password_secret_ref is required for password reset")

        user = self._fetch_user(emp_no)
        if user is None:
            raise JhemrIdentityError("existing user not found; password reset refused")
        user_id = str(user["user_id"])
        if date_str is None:
            date_str = get_shanghai_date_str()
        password_fields = compute_password_fields(user_id, self.password_secret_ref, date_str)

        conn = self._ensure_conn()
        try:
            affected = self._execute_write(
                "UPDATE jhemr.users SET user_pwd_sm = %s, is_sm = %s, "
                "pwd_modify_time = CURRENT_TIMESTAMP "
                "WHERE user_id = %s AND db_user = %s AND hospital_no = %s",
                (
                    password_fields["user_pwd_sm"],
                    int(password_fields["is_sm"]),
                    user_id,
                    emp_no,
                    self.hospital_no,
                ),
            )
            if affected != 1:
                raise JhemrIdentityError(f"password reset affected {affected} rows; expected 1")
            verified = self._fetch_one(
                "SELECT user_pwd_sm, is_sm FROM jhemr.users "
                "WHERE user_id = %s AND db_user = %s AND hospital_no = %s",
                (user_id, emp_no, self.hospital_no),
            )
            if not verified or verified.get("user_pwd_sm") != password_fields["user_pwd_sm"]:
                raise JhemrIdentityError("password reset read-back mismatch")
            if str(verified.get("is_sm")) != str(password_fields["is_sm"]):
                raise JhemrIdentityError("password algorithm read-back mismatch")
            conn.commit()
        except Exception as exc:
            try:
                conn.rollback()
            except Exception:
                pass
            return {
                "status": "failed",
                "error": f"{type(exc).__name__}: {str(exc)[:300]}",
                "rolled_back": True,
            }
        return {"status": "success", "password_initialized": True, "pwd_set_date": date_str}
