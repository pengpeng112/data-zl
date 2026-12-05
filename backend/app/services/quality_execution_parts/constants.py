# -*- coding: utf-8 -*-
"""quality_execution_parts 常量与契约值（215 Day5 拆分自 quality_execution_service）。

拆分原则：常量对象身份全局唯一；门面 quality_execution_service 从本包重导出，
保持旧命名空间表面不变（测试与 API 消费者零改动）。
"""

WORKER_ACTOR = "system:quality_worker"

RUN_STATUSES = (
    "queued", "waiting_window", "running", "succeeded", "partial", "failed", "cancelled", "blocked",
)
RUN_ACTIVE_STATUSES = ("queued", "waiting_window", "running")
RUN_TERMINAL_STATUSES = ("succeeded", "partial", "failed", "cancelled", "blocked")
RECHECK_SUBSTATUSES = ("none", "pending", "passed", "failed", "blocked")
VERIFICATION_POLICIES = ("manual", "auto_recheck_manual_close")
RECHECK_POLICIES = ("auto", "manual")

# 连接类错误（可有限退避重试）；语法/权限/口径问题直接 blocked（207 §4.3）
RETRYABLE_ERROR_CODES = {"CONNECTION", "TIMEOUT"}

NOTIFY_POOL_RECIPIENT = "__pool__:quality_admin"
