# -*- coding: utf-8 -*-
"""质量执行链异常（215 Day5 拆分自 quality_execution_service）。

异常类身份唯一：门面重导出同一类对象，消费者 except 子句不受拆分影响。
"""


class RunValidationError(Exception):
    """运行单创建参数非法（路由层 422）。"""


class RunBlockedError(Exception):
    """运行单整体不可执行（仍落 blocked 运行单留证，不虚报已排队）。"""


class RunStateError(Exception):
    """运行单状态冲突（路由层 409）。"""
