# r205 夜窗执行准备包（r205-20260926，白天离线生成，未运行任何采集）

> 生成：2026-09-27（第 2 次运行/白天段）；scope_hash 096ad6ee… 仍有效（06:26 平台重拉比对一致）。
> 服务器目标目录：`/opt/data-asset/evidence/r205-reexploration-20260926/configs/`（新目录，不触碰 188 旧队列）。
> 采集器：harvest_r188_lowload.py 两侧 SHA `8340f579e406d0ac` 已复核一致（2026-09-27）。

## 夜窗执行顺序（获夜窗批准后；当前 approval_gaps #1 仍未落实）

1. **R3 试点（manual，不进 driver）**——五个 pilot 逐个跑，每个通过才继续：
   ```
   docker exec -i data-asset-api python /opt/data-asset/evidence/r188-exploration-20260913/scripts/harvest_r188_lowload.py \
     --config /opt/data-asset/evidence/r205-reexploration-20260926/configs/pilot_r205_oracle.json \
     --checkpoint /opt/data-asset/evidence/r205-reexploration-20260926/checkpoints/pilot_oracle.ckpt.json \
     --output /opt/data-asset/evidence/r205-reexploration-20260926/snapshots/pilot_oracle.snapshot.json \
     --logs /opt/data-asset/evidence/r205-reexploration-20260926/logs/pilot_oracle.log.jsonl \
     --credential-file /etc/data-asset/credentials/emergency_clinic_oracle_10_10_10_120.readonly \
     --limit-schemas CLINIC
   ```
   （采集器直接引用 188 scripts 目录（SHA 已核一致）；其余 pilot 换对应 config/credential，
   `--limit-schemas` 取各 pilot json 的 `_limit_schemas`；
   vastbase pilot 失败项落 dialect_errors 不中断，判 PARTIAL/UNSUPPORTED 如实定级）
   第六个 pilot = cache：按 `cache_probe_plan.md` 人工执行（JDBC 通道）。
2. **R4 正式队列（driver）**——pilot 通过后：
   ```
   docker exec -i data-asset-api python /opt/data-asset/evidence/r188-exploration-20260913/scripts/run_r188_night.py \
     --queue /opt/data-asset/evidence/r205-reexploration-20260926/configs/queue_r205_main.json \
     --evidence-dir /opt/data-asset/evidence/r205-reexploration-20260926 \
     --script /opt/data-asset/evidence/r188-exploration-20260913/scripts/harvest_r188_lowload.py
   ```
   （driver/采集器均不改代码；逐夜重跑同 queue 即续跑，done 源自动跳过）
3. **每源完成**：diff 对照 `_scratch/r188_night1_snaps/` 同源快照与平台现值 → 分源产物落
   `output_r205/r205-20260926/sources/<source_code>/` → checkpoint.json 原子更新。

## 队列要点
- 31 源入队（R5 波次序），每夜上限=墙钟 12,600s；物理库上限放开（用户 2026-09-26 授权），
  但源级安全预算不变（500 SQL/10min DB/45min 墙钟，任一到即断点）。
- 排除 6 项及原因见 queue_r205_main.json `excluded_with_reason`（受阻池不硬试）。
- JHEMR（vastbase）经 PGEngine（ENGINES 无 vastbase 项），config engine=postgresql + engine_note。

## 本包文件
- `configs/pilot_r205_{oracle,mysql,sqlserver,postgresql,vastbase}.json` ×5
- `configs/<source_code>.json` ×31（正式）
- `configs/queue_r205_main.json`（含排除清单）
- `cache_probe_plan.md`
