# -*- coding: utf-8 -*-
"""JHEMR 身份适配器常量（215 Day5 拆分自 jhemr_identity_adapter）。"""

from __future__ import annotations

import os

JHEMR_HOSPITAL_NO = "49557032X"
ACCOUNT_STATUS_ACTIVE = 0
ACCOUNT_STATUS_LOCKED = 8

# Classification -> role group. 药师 (pharmacist) reuses the doctor group per
# user-confirmed policy (no pharmacist-specific role exists in JHEMR).
ROLE_GROUP_MAP = {"doctor": "001", "pharmacist": "001", "nurse": "002"}

# Verified authorization chain (doc 103 §13):
#   001 -> role 25  临床医疗      -> DOCTOR/0 住院医师
#   002 -> role 101 临床护理-护士 -> NURSE/1  责任护士
ROLE_CHAIN = {
    "001": {
        "role_id": "25",
        "role_name": "临床医疗",
        "default_role": "DOCTOR/0",
        "default_name": "住院医师",
    },
    "002": {
        "role_id": "101",
        "role_name": "临床护理-护士",
        "default_role": "NURSE/1",
        "default_name": "责任护士",
    },
}

WRITE_POLICY = "identity_account_sync"

TEMPLATE_VERSION = "jhemr-login-v1"

# Never written by this adapter (documented guardrail).
FORBIDDEN_WRITE_TABLES = (
    "jhauth_user_vs_role",
    "jhauth_user_vs_permission",
    "user_pwd",
    "user_pwd_sm",
)

CONTROL_MODE_DEFAULTS = {
    "in_sign_way": "0,2,4",
    "login_way": "0,2,4",
    "in_pic_mode": "2,2,2",
    "sign_box": "0",
    "default_loginway": "",
    "double_login": "-1",
}

SUBLOGIN_DEFAULTS = [
    {"file_visit_type": "2", "login_way": "0"},
    {"file_visit_type": "2", "login_way": "2"},
    {"file_visit_type": "2", "login_way": "4"},
]

SUBSIGN_DEFAULTS = [
    {"file_visit_type": "2", "sign_way": "0", "picmode": "2", "default_flag": "1"},
    {"file_visit_type": "2", "sign_way": "2", "picmode": "2", "default_flag": "0"},
    {"file_visit_type": "2", "sign_way": "4", "picmode": "2", "default_flag": "0"},
]

# users columns that must never appear in plaintext in snapshots/audit/logs.
SENSITIVE_USER_FIELDS = {
    "user_pwd",
    "user_pwd_sm",
    "is_sm",
    "identification",
    "phonenumber",
    "ca_no",
    "user_pki",
    "expiry_date_user_pki",
    "expired_time_user_pki",
    "mailbox",
    "wechat",
}

_DEFAULT_DB_HOST = "10.10.8.177"
_DEFAULT_DB_PORT = 5432
_DEFAULT_DB_NAME = "jhemr"
_DEFAULT_JUMP_KEY = os.path.join(os.path.expanduser("~"), ".ssh", "id_ed25519_ai")
_DEFAULT_KNOWN_HOSTS = os.path.join(os.path.expanduser("~"), ".ssh", "known_hosts")
