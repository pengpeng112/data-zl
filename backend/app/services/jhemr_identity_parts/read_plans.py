# -*- coding: utf-8 -*-
"""受控读取与 dry-run 计划 Mixin：快照/基线/规范化（只读，无写事务）。

215 Day5 拆分自 jhemr_identity_adapter（方法体零改动搬运）。
"""

from __future__ import annotations

from typing import Any

from .constants import (
    CONTROL_MODE_DEFAULTS,
    ROLE_GROUP_MAP,
    SENSITIVE_USER_FIELDS,
    SUBLOGIN_DEFAULTS,
    SUBSIGN_DEFAULTS,
)
from .errors import JhemrIdentityError
from .helpers import _mask


class ReadPlansMixin:
    def snapshot_user(self, emp_no: str) -> dict | None:
        row = self._fetch_user(emp_no)
        if row is None:
            return None
        return self._mask_user_row(row)

    def user_exists(self, emp_no: str) -> bool:
        row = self._fetch_one(
            "SELECT db_user FROM jhemr.users WHERE db_user = %s AND hospital_no = %s",
            (str(emp_no).strip(), self.hospital_no),
        )
        return row is not None

    def snapshot_user_dept(self, emp_no: str) -> list[dict]:
        user = self._fetch_user(emp_no)
        if user is None:
            return []
        rows = self._fetch_all(
            "SELECT user_id, user_dept, hospital_no, default_dept_flag, state, "
            "start_date, end_date FROM jhemr.user_dept "
            "WHERE user_id = %s AND hospital_no = %s ORDER BY user_dept",
            (user["user_id"], self.hospital_no),
        )
        return [self._jsonable(row) for row in rows]

    def snapshot_role_groups(self, emp_no: str) -> list[dict]:
        user = self._fetch_user(emp_no)
        if user is None:
            return []
        rows = self._fetch_all(
            "SELECT user_id, role_group_id, hospital_no "
            "FROM jhemr.jhauth_user_vs_role_group "
            "WHERE user_id = %s AND hospital_no = %s ORDER BY role_group_id",
            (user["user_id"], self.hospital_no),
        )
        return [self._jsonable(row) for row in rows]

    def snapshot_control_mode(self, emp_no: str) -> dict | None:
        user = self._fetch_user(emp_no)
        if user is None:
            return None
        return self._fetch_one(
            "SELECT * FROM jhemr.users_control_mode WHERE user_id = %s AND hospital_no = %s",
            (user["user_id"], self.hospital_no),
        )

    def snapshot_sublogin(self, emp_no: str) -> list[dict]:
        user = self._fetch_user(emp_no)
        if user is None:
            return []
        return self._fetch_all(
            "SELECT * FROM jhemr.users_sublogin WHERE user_id = %s AND hospital_no = %s",
            (user["user_id"], self.hospital_no),
        )

    def snapshot_subsign(self, emp_no: str) -> list[dict]:
        user = self._fetch_user(emp_no)
        if user is None:
            return []
        return self._fetch_all(
            "SELECT * FROM jhemr.users_subsign WHERE user_id = %s AND hospital_no = %s",
            (user["user_id"], self.hospital_no),
        )

    def get_baseline_accounts(self, classification: str, limit: int = 3) -> list[dict]:
        role_group = ROLE_GROUP_MAP.get(classification, "001")
        rows = self._fetch_all(
            "SELECT u.db_user, u.account_status, u.user_type, u.is_sm "
            "FROM jhemr.users u "
            "JOIN jhemr.jhauth_user_vs_role_group rg "
            "ON u.user_id = rg.user_id AND u.hospital_no = rg.hospital_no "
            "WHERE rg.role_group_id = %s AND u.hospital_no = %s "
            "AND u.account_status = '0' ORDER BY u.db_user LIMIT %s",
            (role_group, self.hospital_no, limit),
        )
        return [self._mask_user_row(r) for r in rows]

    def read_account_state(self, user_id: str) -> dict[str, Any] | None:
        """186 I3：读单个 JHEMR 账号状态（含锁定时间，供恢复归因）。"""
        emp = str(user_id or "").strip()
        if not emp:
            raise JhemrIdentityError("user_id must not be empty")
        return self._fetch_one(
            "SELECT user_id, account_status, locked_time FROM jhemr.users "
            "WHERE user_id = %s AND hospital_no = %s",
            (emp, self.hospital_no),
        )

    def dry_run_single_user(self, emp_no: str, classification: str, dept_codes: list[str], role_group_code: str) -> list[dict]:
        classification_key, role_group_code, dept_codes = self._normalize_inputs(classification, dept_codes, role_group_code)
        actions: list[dict] = []
        user = self._fetch_user(emp_no)

        if user is None:
            actions.append({"action": "create_user", "table": "users", "fields": {"db_user": emp_no, "hospital_no": self.hospital_no}})
            actions.append({"action": "create_password", "table": "users", "fields": {"algorithm": "SM4/ECB/PKCS7", "encoding": "Base64"}})
            for idx, dept in enumerate(dept_codes):
                actions.append({"action": "insert", "table": "user_dept", "fields": {"user_dept": dept, "default_dept_flag": "1" if idx == 0 else "0"}})
            actions.append({"action": "insert", "table": "jhauth_user_vs_role_group", "fields": {"role_group_id": role_group_code}})
            actions.append({"action": "insert", "table": "users_control_mode", "fields": CONTROL_MODE_DEFAULTS})
            actions.append({"action": "insert", "table": "users_sublogin", "fields": {"count": len(SUBLOGIN_DEFAULTS)}})
            actions.append({"action": "insert", "table": "users_subsign", "fields": {"count": len(SUBSIGN_DEFAULTS)}})
            return actions

        user_id = user["user_id"]
        existing_rg = self._fetch_one(
            "SELECT role_group_id FROM jhemr.jhauth_user_vs_role_group "
            "WHERE user_id = %s AND role_group_id = %s AND hospital_no = %s",
            (user_id, role_group_code, self.hospital_no),
        )
        if existing_rg is None:
            actions.append({"action": "insert", "table": "jhauth_user_vs_role_group", "fields": {"role_group_id": role_group_code}})
        else:
            actions.append({"action": "skip_exists", "table": "jhauth_user_vs_role_group"})

        existing_depts = self._existing_dept_codes(user_id)
        for dept in dept_codes:
            if dept in existing_depts:
                actions.append({"action": "skip_exists", "table": "user_dept", "dept_code": dept})
            else:
                actions.append({"action": "insert", "table": "user_dept", "fields": {"user_dept": dept}})
        return actions

    def _normalize_inputs(self, classification: str, dept_codes: list[str], role_group_code: str) -> tuple[str, str, list[str]]:
        classification_key = (classification or "").strip().lower()
        if classification_key not in ROLE_GROUP_MAP:
            raise JhemrIdentityError(f"unsupported classification '{classification}'")
        expected_group = ROLE_GROUP_MAP[classification_key]
        role_group_code = (role_group_code or "").strip()
        if not role_group_code:
            role_group_code = expected_group
        if role_group_code != expected_group:
            raise JhemrIdentityError(f"role_group_code '{role_group_code}' != expected '{expected_group}'")
        cleaned: list[str] = []
        seen: set[str] = set()
        for dept_code in dept_codes or []:
            text = str(dept_code or "").strip()
            if text and text not in seen:
                seen.add(text)
                cleaned.append(text)
        return classification_key, role_group_code, cleaned

    def _fetch_user(self, emp_no: str) -> dict | None:
        return self._fetch_one(
            "SELECT * FROM jhemr.users WHERE db_user = %s AND hospital_no = %s",
            (str(emp_no or "").strip(), self.hospital_no),
        )

    def _existing_dept_codes(self, user_id) -> set[str]:
        rows = self._fetch_all(
            "SELECT user_dept FROM jhemr.user_dept WHERE user_id = %s AND hospital_no = %s",
            (user_id, self.hospital_no),
        )
        return {str(row["user_dept"]) for row in rows if row.get("user_dept") is not None}

    def _mask_user_row(self, row: dict) -> dict:
        safe: dict = {}
        for key, value in row.items():
            if str(key).lower() in SENSITIVE_USER_FIELDS:
                safe[key] = _mask(value)
            else:
                safe[key] = self._jsonable_value(value)
        return safe

    def _jsonable(self, row: dict) -> dict:
        return {key: self._jsonable_value(value) for key, value in row.items()}

    @staticmethod
    def _jsonable_value(value):
        if hasattr(value, "isoformat"):
            return value.isoformat()
        return value
