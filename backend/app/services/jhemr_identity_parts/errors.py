# -*- coding: utf-8 -*-
"""JHEMR 身份适配器异常（215 Day5 拆分自 jhemr_identity_adapter）。"""


class JhemrIdentityError(RuntimeError):
    """Raised for JHEMR identity-sync failures (connection, schema, policy)."""
