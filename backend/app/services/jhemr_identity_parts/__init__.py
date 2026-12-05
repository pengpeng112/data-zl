# -*- coding: utf-8 -*-
"""jhemr_identity_parts：JHEMR 身份适配器拆分子模块（215 Day5）。

门面 ``app.services.jhemr_identity_adapter`` 的 ``JhemrIdentityAdapter`` 由
本包三个 Mixin 组合而成（单一类对象身份不变，测试对实例/子类的 patch 不受影响）：
  lifecycle.py     连接生命周期 + 隧道 + 读写原语（StrictHostKeyChecking/
                   UserKnownHostsFile 严格校验在此文件）
  read_plans.py    受控读取与 dry-run 计划（快照/基线/规范化）
  write_actions.py 全量建户/对齐/密码初始化（写事务 + 提交前回读）
  batch_actions.py 定向批量动作（职称/科室/登录签名缺口/锁定与受控恢复）
常量与纯助手在 constants.py / helpers.py / errors.py。
"""
