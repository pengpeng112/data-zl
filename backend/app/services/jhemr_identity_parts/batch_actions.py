# -*- coding: utf-8 -*-
"""定向批量动作 Mixin：职称/科室/登录签名缺口/锁定与受控恢复（单事务批次）。

215 Day5 拆分自 jhemr_identity_adapter（方法体零改动搬运）。
"""

from __future__ import annotations

from typing import Any

from .constants import ACCOUNT_STATUS_ACTIVE, ACCOUNT_STATUS_LOCKED, CONTROL_MODE_DEFAULTS
from .errors import JhemrIdentityError
from .helpers import _normalize_raw_time


class BatchActionsMixin:
    def update_education_title_only(
        self,
        user_id: str,
        education_title: str,
        *,
        expected_current: str | None = None,
    ) -> dict[str, Any]:
        """Update only ``users.education_title`` and verify it before commit.

        This deliberately does not call :meth:`align_existing_user`, whose
        normal identity reconciliation also touches role and department
        tables.  The daily title subtask has a narrower write contract.
        """
        normalized = str(education_title or "").strip()
        if not normalized:
            raise JhemrIdentityError("education_title must not be empty")
        current_row = self._fetch_one(
            "SELECT user_id, education_title FROM jhemr.users "
            "WHERE user_id = %s AND hospital_no = %s FOR UPDATE",
            (str(user_id).strip(), self.hospital_no),
        )
        if current_row is None:
            return {"status": "missing_target"}
        current = str(current_row.get("education_title") or "").strip() or None
        if current != expected_current:
            raise JhemrIdentityError("target_changed_after_plan")
        if current == normalized:
            return {"status": "skipped", "reason": "already_equal"}
        conn = self._ensure_conn()
        try:
            affected = self._execute_write(
                "UPDATE jhemr.users SET education_title = %s "
                "WHERE user_id = %s AND hospital_no = %s",
                (normalized, str(user_id).strip(), self.hospital_no),
            )
            if affected != 1:
                raise JhemrIdentityError(
                    f"education_title update affected {affected} rows; expected 1"
                )
            verified = self._fetch_one(
                "SELECT education_title FROM jhemr.users "
                "WHERE user_id = %s AND hospital_no = %s",
                (str(user_id).strip(), self.hospital_no),
            )
            if not verified or str(verified.get("education_title") or "").strip() != normalized:
                raise JhemrIdentityError("education_title read-back mismatch")
            conn.commit()
            return {"status": "success", "rows_affected": 1}
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise

    def apply_user_dept_changes(
        self,
        *,
        dept_adds: list[tuple[str, str]],
        primary_changes: list[tuple[str, str | None, str]],
    ) -> dict[str, Any]:
        """Single-transaction user-dept reconciliation (plan-107 additive rule).

        ``dept_adds`` insert missing ``user_dept`` rows (never delete).  A
        ``primary_changes`` entry updates ``users.user_dept`` and migrates the
        single ``default_dept_flag`` row to the new primary.  Old values are
        re-verified under lock; any failure rolls back the whole batch and the
        final state is read back before commit.
        """
        conn = self._ensure_conn()
        dept_rows_added = 0
        primary_updated = 0
        try:
            for emp_no, old_primary, new_primary in primary_changes:
                current = self._fetch_one(
                    "SELECT user_id, user_dept FROM jhemr.users "
                    "WHERE user_id = %s AND hospital_no = %s FOR UPDATE",
                    (emp_no, self.hospital_no),
                )
                if current is None:
                    raise JhemrIdentityError("primary target missing after plan")
                current_primary = str(current.get("user_dept") or "").strip() or None
                if current_primary != (str(old_primary).strip() if old_primary else None):
                    raise JhemrIdentityError("target_changed_after_plan")
                affected = self._execute_write(
                    "UPDATE jhemr.users SET user_dept = %s "
                    "WHERE user_id = %s AND hospital_no = %s",
                    (new_primary, emp_no, self.hospital_no),
                )
                if affected != 1:
                    raise JhemrIdentityError(
                        f"primary dept update affected {affected} rows; expected 1"
                    )
                primary_updated += 1

            for emp_no, dept_code in dept_adds:
                exists = self._fetch_one(
                    "SELECT user_id FROM jhemr.user_dept "
                    "WHERE user_id = %s AND hospital_no = %s AND user_dept = %s FOR UPDATE",
                    (emp_no, self.hospital_no, dept_code),
                )
                if exists is not None:
                    continue
                affected = self._execute_write(
                    "INSERT INTO jhemr.user_dept "
                    "(user_id, user_dept, hospital_no, default_dept_flag, state, synchro_flag) "
                    "VALUES (%s, %s, %s, 0, 0, 1)",
                    (emp_no, dept_code, self.hospital_no),
                )
                if affected != 1:
                    raise JhemrIdentityError(
                        f"user_dept insert affected {affected} rows; expected 1"
                    )
                dept_rows_added += 1

            for emp_no, _old_primary, new_primary in primary_changes:
                self._execute_write(
                    "UPDATE jhemr.user_dept SET default_dept_flag = 0 "
                    "WHERE user_id = %s AND hospital_no = %s AND default_dept_flag = 1 "
                    "AND user_dept <> %s",
                    (emp_no, self.hospital_no, new_primary),
                )
                flagged = self._fetch_one(
                    "SELECT user_id FROM jhemr.user_dept "
                    "WHERE user_id = %s AND hospital_no = %s AND user_dept = %s "
                    "AND default_dept_flag = 1",
                    (emp_no, self.hospital_no, new_primary),
                )
                if flagged is None:
                    exists = self._fetch_one(
                        "SELECT user_id FROM jhemr.user_dept "
                        "WHERE user_id = %s AND hospital_no = %s AND user_dept = %s",
                        (emp_no, self.hospital_no, new_primary),
                    )
                    if exists is None:
                        affected = self._execute_write(
                            "INSERT INTO jhemr.user_dept "
                            "(user_id, user_dept, hospital_no, default_dept_flag, state, synchro_flag) "
                            "VALUES (%s, %s, %s, 1, 0, 1)",
                            (emp_no, new_primary, self.hospital_no),
                        )
                        if affected != 1:
                            raise JhemrIdentityError("default dept row insert failed")
                        dept_rows_added += 1
                    else:
                        affected = self._execute_write(
                            "UPDATE jhemr.user_dept SET default_dept_flag = 1 "
                            "WHERE user_id = %s AND hospital_no = %s AND user_dept = %s",
                            (emp_no, self.hospital_no, new_primary),
                        )
                        if affected != 1:
                            raise JhemrIdentityError("default dept flag update failed")

            for emp_no, dept_code in dept_adds:
                row = self._fetch_one(
                    "SELECT user_id FROM jhemr.user_dept "
                    "WHERE user_id = %s AND hospital_no = %s AND user_dept = %s",
                    (emp_no, self.hospital_no, dept_code),
                )
                if row is None:
                    raise JhemrIdentityError("user_dept read-back mismatch")
            for emp_no, _old_primary, new_primary in primary_changes:
                user = self._fetch_one(
                    "SELECT user_dept FROM jhemr.users "
                    "WHERE user_id = %s AND hospital_no = %s",
                    (emp_no, self.hospital_no),
                )
                if user is None or str(user.get("user_dept") or "").strip() != new_primary:
                    raise JhemrIdentityError("primary dept read-back mismatch")
                defaults = self._fetch_all(
                    "SELECT user_dept FROM jhemr.user_dept "
                    "WHERE user_id = %s AND hospital_no = %s AND default_dept_flag = 1",
                    (emp_no, self.hospital_no),
                )
                if len(defaults) != 1 or str(defaults[0].get("user_dept") or "").strip() != new_primary:
                    raise JhemrIdentityError("default dept flag read-back mismatch")

            conn.commit()
            return {
                "status": "success",
                "dept_rows_added": dept_rows_added,
                "primary_updated": primary_updated,
            }
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise

    def apply_login_sign_gaps(
        self,
        repairs: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Fill missing login/sign control rows. Additive only; one transaction.

        Each repair may insert ``users_control_mode`` if absent, insert missing
        ``users_sublogin`` / ``users_subsign`` ways ``0/2/4``, and set
        ``default_flag=1`` on ``sign_way=0`` only when the user currently has
        no default. Existing extra ways and existing defaults are not changed.
        """
        conn = self._ensure_conn()
        control_inserted = 0
        sublogin_inserted = 0
        subsign_inserted = 0
        default_repaired = 0
        try:
            for item in repairs:
                emp_no = str(item.get("user_id") or "").strip()
                if not emp_no:
                    raise JhemrIdentityError("login_sign repair missing user_id")
                user = self._fetch_one(
                    "SELECT user_id FROM jhemr.users "
                    "WHERE user_id = %s AND hospital_no = %s FOR UPDATE",
                    (emp_no, self.hospital_no),
                )
                if user is None:
                    raise JhemrIdentityError("login_sign target missing after plan")

                if item.get("insert_control"):
                    existing_cm = self._fetch_one(
                        "SELECT user_id FROM jhemr.users_control_mode "
                        "WHERE user_id = %s AND hospital_no = %s FOR UPDATE",
                        (emp_no, self.hospital_no),
                    )
                    if existing_cm is None:
                        affected = self._execute_write(
                            "INSERT INTO jhemr.users_control_mode "
                            "(user_id, hospital_no, in_sign_way, login_way, in_pic_mode, "
                            "sign_box, default_loginway, double_login, "
                            "last_modify_date, last_modify_user_id) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP, %s)",
                            (
                                emp_no,
                                self.hospital_no,
                                CONTROL_MODE_DEFAULTS["in_sign_way"],
                                CONTROL_MODE_DEFAULTS["login_way"],
                                CONTROL_MODE_DEFAULTS["in_pic_mode"],
                                CONTROL_MODE_DEFAULTS["sign_box"],
                                CONTROL_MODE_DEFAULTS["default_loginway"],
                                CONTROL_MODE_DEFAULTS["double_login"],
                                self.sync_operator_id,
                            ),
                        )
                        if affected != 1:
                            raise JhemrIdentityError("users_control_mode insert failed")
                        control_inserted += 1

                # The sync account holds SELECT+INSERT only on users_sublogin /
                # users_subsign; PostgreSQL rejects SELECT ... FOR UPDATE there
                # (needs UPDATE privilege). The jhemr.users row lock above already
                # serialises repairs for one user, so plain existence checks suffice.
                for login_way in item.get("login_ways") or []:
                    way = str(login_way)
                    existing_sl = self._fetch_one(
                        "SELECT user_id FROM jhemr.users_sublogin "
                        "WHERE user_id = %s AND hospital_no = %s "
                        "AND file_visit_type = '2' AND login_way = %s",
                        (emp_no, self.hospital_no, way),
                    )
                    if existing_sl is not None:
                        continue
                    affected = self._execute_write(
                        "INSERT INTO jhemr.users_sublogin "
                        "(user_id, hospital_no, file_visit_type, login_way, last_modify_time) "
                        "VALUES (%s, %s, '2', %s, CURRENT_TIMESTAMP)",
                        (emp_no, self.hospital_no, way),
                    )
                    if affected != 1:
                        raise JhemrIdentityError("users_sublogin insert failed")
                    sublogin_inserted += 1

                for sign in item.get("sign_ways") or []:
                    way = str(sign["sign_way"])
                    default_flag = str(sign.get("default_flag") or "0")
                    existing_ss = self._fetch_one(
                        "SELECT user_id FROM jhemr.users_subsign "
                        "WHERE user_id = %s AND hospital_no = %s "
                        "AND file_visit_type = '2' AND sign_way = %s",
                        (emp_no, self.hospital_no, way),
                    )
                    if existing_ss is not None:
                        continue
                    picmode = str(sign.get("picmode") or "2")
                    affected = self._execute_write(
                        "INSERT INTO jhemr.users_subsign "
                        "(user_id, hospital_no, file_visit_type, sign_way, picmode, "
                        "default_flag, last_modify_time) "
                        "VALUES (%s, %s, '2', %s, %s, %s, CURRENT_TIMESTAMP)",
                        (emp_no, self.hospital_no, way, picmode, default_flag),
                    )
                    if affected != 1:
                        raise JhemrIdentityError("users_subsign insert failed")
                    subsign_inserted += 1

                if item.get("fix_default"):
                    defaults = self._fetch_all(
                        "SELECT sign_way FROM jhemr.users_subsign "
                        "WHERE user_id = %s AND hospital_no = %s "
                        "AND file_visit_type = '2' AND default_flag = '1'",
                        (emp_no, self.hospital_no),
                    )
                    if not defaults:
                        affected = self._execute_write(
                            "UPDATE jhemr.users_subsign SET default_flag = '1', "
                            "last_modify_time = CURRENT_TIMESTAMP "
                            "WHERE user_id = %s AND hospital_no = %s "
                            "AND file_visit_type = '2' AND sign_way = '0'",
                            (emp_no, self.hospital_no),
                        )
                        if affected != 1:
                            raise JhemrIdentityError("users_subsign default repair failed")
                        default_repaired += 1

                cm = self._fetch_one(
                    "SELECT user_id FROM jhemr.users_control_mode "
                    "WHERE user_id = %s AND hospital_no = %s",
                    (emp_no, self.hospital_no),
                )
                if cm is None:
                    raise JhemrIdentityError("users_control_mode read-back mismatch")
                gap_actions: list[dict[str, Any]] = []
                extra = self._fill_sign_gaps_for_logins(emp_no, gap_actions)
                subsign_inserted += extra
                logins = {
                    str(r.get("login_way"))
                    for r in self._fetch_all(
                        "SELECT login_way FROM jhemr.users_sublogin "
                        "WHERE user_id = %s AND hospital_no = %s AND file_visit_type = '2'",
                        (emp_no, self.hospital_no),
                    )
                }
                signs = self._fetch_all(
                    "SELECT sign_way, default_flag FROM jhemr.users_subsign "
                    "WHERE user_id = %s AND hospital_no = %s AND file_visit_type = '2'",
                    (emp_no, self.hospital_no),
                )
                sign_ways = {str(r.get("sign_way")) for r in signs}
                if not logins.issubset(sign_ways):
                    raise JhemrIdentityError("users_subsign missing counterpart for login_way")
                default_count = sum(1 for r in signs if str(r.get("default_flag")) == "1")
                if default_count < 1:
                    raise JhemrIdentityError("users_subsign default read-back mismatch")

            conn.commit()
            return {
                "status": "success",
                "control_inserted": control_inserted,
                "sublogin_inserted": sublogin_inserted,
                "subsign_inserted": subsign_inserted,
                "default_repaired": default_repaired,
            }
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise

    def lock_account(self, user_id: str) -> dict[str, Any]:
        """Lock one JHEMR login: account_status=8 and locked_time, never DELETE.

        Live contract (103): active=0, lock=8 plus non-null locked_time.
        Already-locked accounts are idempotent skips. Missing users are
        reported, not created. ``state`` is left unchanged.
        """
        emp = str(user_id or "").strip()
        if not emp:
            raise JhemrIdentityError("user_id must not be empty")
        current = self._fetch_one(
            "SELECT user_id, account_status, locked_time FROM jhemr.users "
            "WHERE user_id = %s AND hospital_no = %s FOR UPDATE",
            (emp, self.hospital_no),
        )
        if current is None:
            return {"status": "missing_target"}
        status = current.get("account_status")
        if str(status).strip() == str(ACCOUNT_STATUS_LOCKED):
            return {"status": "skipped", "reason": "already_locked", "account_status": ACCOUNT_STATUS_LOCKED}
        conn = self._ensure_conn()
        try:
            affected = self._execute_write(
                "UPDATE jhemr.users SET account_status = %s, locked_time = CURRENT_TIMESTAMP "
                "WHERE user_id = %s AND hospital_no = %s AND CAST(account_status AS TEXT) = %s",
                (ACCOUNT_STATUS_LOCKED, emp, self.hospital_no, str(ACCOUNT_STATUS_ACTIVE)),
            )
            if affected != 1:
                raise JhemrIdentityError(
                    f"account lock update affected {affected} rows; expected 1"
                )
            verified = self._fetch_one(
                "SELECT account_status, locked_time FROM jhemr.users "
                "WHERE user_id = %s AND hospital_no = %s",
                (emp, self.hospital_no),
            )
            if (
                not verified
                or str(verified.get("account_status")).strip() != str(ACCOUNT_STATUS_LOCKED)
                or verified.get("locked_time") is None
            ):
                raise JhemrIdentityError("account lock read-back mismatch")
            conn.commit()
            return {
                "status": "success",
                "rows_affected": 1,
                "account_status": ACCOUNT_STATUS_LOCKED,
                # 186 v1.10 P0-9：停用证据用目标原始时间值（无时区换算），
                # 供恢复阶段做“精确不变”比对，不再是带容差的时刻。
                "locked_time_raw": _normalize_raw_time(verified.get("locked_time")),
            }
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise

    def unlock_account(
        self,
        user_id: str,
        *,
        origin_disable: dict | None = None,
    ) -> dict[str, Any]:
        """186 v1.10 §13.3/P0-9：受控恢复 8→0（变更检测 CAS，不是所有权证明）。

        语义边界：本方法只验证“平台持久停用证据（origin_disable）中的目标
        原始时间值与当前行 locked_time 精确不变”，并以此做条件更新
        （CAST(account_status AS TEXT)='8'）。时间一致不证明锁归本规则所有
        ——锁所有权证据（attempt_id、指纹、rule_version 匹配）在编排/门禁层
        关闭；这里承担的是目标行未被再次修改的变更检测。

        origin_disable keys：``attempt_id``(int)、``target_raw_time``(str|None)、
        ``target_account_fingerprint``(str)、``rule_version``(str)。
        - status==0 → skipped already_enabled（幂等）。
        - status!=8 → blocked unexpected_state（不动）。
        - origin 缺失 / 任一侧原始时间缺失 → blocked attribution_unknown。
        - 当前值与 origin 值精确比对（同一规范化后字符串全等，无 ±容差、
          无时区换算）不等 → blocked attribution_target_changed。
        - 条件 UPDATE rowcount!=1 → 重读分类（并发已恢复 → skipped
          already_enabled；否则 raise 回滚）。
        不重设密码、不重建角色组、只改 account_status。
        """
        emp = str(user_id or "").strip()
        if not emp:
            raise JhemrIdentityError("user_id must not be empty")

        current = self._fetch_one(
            "SELECT user_id, account_status, locked_time FROM jhemr.users "
            "WHERE user_id = %s AND hospital_no = %s FOR UPDATE",
            (emp, self.hospital_no),
        )
        if current is None:
            return {"status": "missing_target"}
        status = str(current.get("account_status")).strip()
        if status == str(ACCOUNT_STATUS_ACTIVE):
            return {"status": "skipped", "reason": "already_enabled", "account_status": ACCOUNT_STATUS_ACTIVE}
        if status != str(ACCOUNT_STATUS_LOCKED):
            return {"status": "blocked", "reason": "unexpected_state", "account_status": status}

        current_raw = _normalize_raw_time(current.get("locked_time"))
        origin_raw = _normalize_raw_time(
            (origin_disable or {}).get("target_raw_time")
            if origin_disable is not None
            else None
        )
        if origin_disable is None or origin_raw is None or current_raw is None:
            return {
                "status": "blocked",
                "reason": "attribution_unknown",
                "lock_attribution": "manual_or_unknown",
            }
        if current_raw != origin_raw:
            return {
                "status": "blocked",
                "reason": "attribution_target_changed",
                "lock_attribution": "manual_or_unknown",
            }

        conn = self._ensure_conn()
        try:
            affected = self._execute_write(
                "UPDATE jhemr.users SET account_status = %s "
                "WHERE user_id = %s AND hospital_no = %s AND CAST(account_status AS TEXT) = %s",
                (ACCOUNT_STATUS_ACTIVE, emp, self.hospital_no, str(ACCOUNT_STATUS_LOCKED)),
            )
            if affected != 1:
                recheck = self._fetch_one(
                    "SELECT account_status FROM jhemr.users "
                    "WHERE user_id = %s AND hospital_no = %s",
                    (emp, self.hospital_no),
                )
                if (
                    recheck is not None
                    and str(recheck.get("account_status")).strip() == str(ACCOUNT_STATUS_ACTIVE)
                ):
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    return {
                        "status": "skipped",
                        "reason": "already_enabled",
                        "account_status": ACCOUNT_STATUS_ACTIVE,
                    }
                raise JhemrIdentityError(
                    f"account unlock update affected {affected} rows; expected 1"
                )
            verified = self._fetch_one(
                "SELECT account_status FROM jhemr.users "
                "WHERE user_id = %s AND hospital_no = %s",
                (emp, self.hospital_no),
            )
            if not verified or str(verified.get("account_status")).strip() != str(ACCOUNT_STATUS_ACTIVE):
                raise JhemrIdentityError("account unlock read-back mismatch")
            conn.commit()
            return {
                "status": "success",
                "rows_affected": 1,
                "account_status": ACCOUNT_STATUS_ACTIVE,
                "lock_attribution": "by_this_rule",
                "origin_disable_attempt_id": origin_disable["attempt_id"],
            }
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise

    def update_education_titles_only(
        self,
        changes: list[tuple[str, str | None, str]],
    ) -> dict[str, Any]:
        """Apply the daily title plan in one JHEMR transaction.

        Every row is locked and compared with the snapshot value. Any
        missing/concurrently changed row, row-count mismatch or read-back
        mismatch rolls back the whole batch.
        """
        conn = self._ensure_conn()
        updated = 0
        skipped = 0
        try:
            for user_id, expected_current, education_title in changes:
                normalized = str(education_title or "").strip()
                if not normalized:
                    raise JhemrIdentityError("education_title must not be empty")
                current_row = self._fetch_one(
                    "SELECT user_id, education_title FROM jhemr.users "
                    "WHERE user_id = %s AND hospital_no = %s FOR UPDATE",
                    (str(user_id).strip(), self.hospital_no),
                )
                if current_row is None:
                    raise JhemrIdentityError("target_user_missing_during_update")
                current = str(current_row.get("education_title") or "").strip() or None
                if current != expected_current:
                    raise JhemrIdentityError("target_changed_after_plan")
                if current == normalized:
                    skipped += 1
                    continue
                affected = self._execute_write(
                    "UPDATE jhemr.users SET education_title = %s "
                    "WHERE user_id = %s AND hospital_no = %s",
                    (normalized, str(user_id).strip(), self.hospital_no),
                )
                if affected != 1:
                    raise JhemrIdentityError(
                        f"education_title update affected {affected} rows; expected 1"
                    )
                verified = self._fetch_one(
                    "SELECT education_title FROM jhemr.users "
                    "WHERE user_id = %s AND hospital_no = %s",
                    (str(user_id).strip(), self.hospital_no),
                )
                if not verified or str(verified.get("education_title") or "").strip() != normalized:
                    raise JhemrIdentityError("education_title read-back mismatch")
                updated += 1
            conn.commit()
            return {"status": "success", "updated": updated, "skipped": skipped}
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
