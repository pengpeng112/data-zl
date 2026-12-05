只读回应第 4 条调度器分歧。我先读分歧表和你点名的代码证据，再逐条给出坚持、让步或修正。分歧表第 4 条是路线取舍。我接着读双方原文和调度实现，避免只按摘要表态。#4 仍坚持不新增调度器。多实例要补的是单活触发，质量开关必须写进现有 `start()`。cron 表和内存限流都不构成换引擎的理由。

## 1. 不新增调度器 — 坚持

`_start_scheduler()` 已经从 `asset_scheduler_jobs` 读 `schedule_cron`，用 `CronTrigger` 注册 `metadata_scan` / `quality_check`；查询调度读 `asset_query_schedules`；质量清单的到期表达式在质量控制表上，由 300 秒 tick 入队。身份夜间还明确拒绝 `host_cron`/`systemd` 与进程内 APScheduler 同时启用（`identity_nightly_scheduler.py` 44–48 行，`multiple_scheduler_providers`）。再加一套「轻量 cron 调度器」是第二写入者。

对方把「表驱动」理解成还缺一个调度器。表和接线已经在 `main.py` 36–70 行。

## 2. 「cron 表驱动方向正确」— 让步原则，修正落点

触发定义放表里、重活交给可领取的 worker，这个原则对。落点仍是现有三张定义（`asset_scheduler_jobs`、查询调度表、质量控制 `schedule_expr`）和现有 `BackgroundScheduler`，不建新表、新引擎。

对方方向判断对，指错了对象。要驱动的 cron 表已经在用。

## 3. 「cron 表解锁多实例」— 修正

`BackgroundScheduler(timezone=...)` 未传 jobstore，触发器在进程内存里。N 个 API 进程会各执行一次 `start()`，同一 cron 响 N 次。定义在表里改变不了这一点，因为现在就是「表 → 各进程内存」。

身份夜间已用 `IdentityDistributedLock` 的 `SELECT … FOR UPDATE` 做到多实例只跑一次。这个模式说明该加锁，不说明该换调度器。

真正会重复开火的是进程内直接执行、且没有跨进程锁的任务：`metadata_scan`、`quality_check`、查询调度。`max_instances=1` 只约束本进程。字典 outbox 的重复只是轮询，领取已是 `FOR UPDATE SKIP LOCKED`。质量入队有小时槽幂等键 `schedule:{control_code}:{YYYYMMDDHH}`，同一槽不会无限插入运行记录；但 `next_run_at` 在无行锁时会被两个 tick 各推进一次，仍可能跳窗。护栏要加在 tick 上。

当前仓库运行脚本是 `uvicorn --workers 1`（`deploy/scripts/run_data_asset_api.sh`）。多实例是扩展场景。扩展时维持单副本单 worker，或只让一个进程 `start()`（沿用身份夜间那种行锁）。执行继续走现有租约。

对方指出进程内调度在多副本下会重复触发，这句成立。「换成 cron 表就能解锁」不成立。重复来自每个进程都 `start()`。

## 4. `start()` 条件 — 坚持，不并入换引擎

`quality_execution_scheduler_enabled` 只包住 `add_job`（约 76 行）。`start()` 条件在 146–147 行，只看 `jobs`、身份夜间、字典推送、查询调度。config 默认 `False`。只开质量执行开关时，tick 注册了也不会跑。这与多实例无关，现有调度器上就要补进条件。

对方这条没有反对，也没有覆盖这个已实锤缺陷。新调度器不先修它，质量周期验收仍然悬空。

## 5. 任务看板 — 坚持只读页

运行中、失败、心跳、租约到期，读现有调度作业、质量运行的 `heartbeat_at`/`lease_owner`/`lease_expires_at`，以及身份侧 `provider_heartbeat_at`。不做新任务系统。

对方没有用看板论证必须换调度器。看板可以并行，不改变路线。

## 6. slowapi 无 `storage_uri` — 坚持分轨

`rate_limit.py` 14–22 行只有 `key_func`、`default_limits`、`enabled`。多 worker 时限额按进程相乘，这是事实。共享存储是限流自己的事，换调度器不会让限额跨进程生效。在 `--workers 1` 下，内存限流与当前部署一致。

对方把限流放进单实例清单是对的。拿它给建议 4 的调度器换代背书则过界。

## 7. 脚本 worker 不能水平扩展 — 修正，运营面让步

`claim_next_run` 按租约领取，注释写明两 worker 不重复执行，过期租约可接管。多开 `quality_worker_207` 是现成路径。脚本形态缺的是常驻监督和只读心跳，不是领取模型。

对方把部署形态说成了模型缺陷。运营面缺失成立，那支持只读页，不支持新引擎。

## 修正后的主张

不新增调度器。扩展 `_start_scheduler`：质量开关并入 `start()`；多副本时触发单活（行锁或继续单进程），执行沿用租约和幂等键；心跳做只读页。slowapi 另案。
