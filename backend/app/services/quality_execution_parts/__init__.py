# -*- coding: utf-8 -*-
"""quality_execution_parts：质量执行链拆分子模块（215 Day5）。

门面 ``app.services.quality_execution_service`` 保持对外契约不变；
本包各模块只承载纯计算/持久化/调度辅助，执行与复测关键编排留在门面。
模块清单：
  constants / clock / errors / scope_window / revision / preflight /
  runlifecycle / executors / aggregation / notifications / scheduling
"""
