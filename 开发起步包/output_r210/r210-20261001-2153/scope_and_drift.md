# r210-20261001-2153 范围与漂移记录（S0）

## 本地 vs 生产容器漂移（证据：../deployed_pipeline_function_hashes.json、../deployment_rbac_readonly.json，2026-10-01 只读采集）

- `dataset_pipeline.py` 四函数（coverage_by_source_year/freeze_version/publish_version/revoke_version）本地与容器不同：容器为 r200 前热补版本。**处置**：本地按210计划继续整改，不覆盖生产；S10 发布前重新采集容器指纹做差异核验（已列入发布准备包清单）。
- `main.py` RBAC 函数（_enforce_rbac 相关）本地与容器不同：本地含 207 质量路由 WIP。**处置**：本任务不改 main.py，datasets router 已在本地与容器挂载（line 703-704）。
- datasets API / dataset_security / dataset_products / dataset models 四文件本地=容器（SHA256 相同），F02—F08 的本地缺口即生产缺口；修复后生产需走 S10 发布。

## 保护域核对（不改动）

- frontend/src/layout + captureMode 8 文件、tools/capture_* 5 脚本：域基线 ../domain_baseline.json，S9 做域哈希核对。
- .agents/skills/*（WIP）、output_r181、output_r186：不触碰。
- 共享文件（README/55/INDEX/210正文）：主AI单一整合，原子批结束统一追加。

## 测试环境

- register_doc --check：0E（仅 info：同号多正文已识别形态）。
- check_test_environment：pure_logic_ready，APP_TEST_DB_URL 未配置 → 纯逻辑先行；DB 集成待 `source tools/dev_env.sh` 隧道+身份核实后执行（计划内，受阻则标待验证）。
- alembic head：a9b8c7d6e5f4（210 迁移续接此 head，单 head 不分叉）。

## 预设文件域与在跑任务核对

- git 脏文件 81 项属 207/203/205 等工作线；无其他 AI 正在编辑 dataset 域五文件（干净状态证实）。本任务编辑域与脏文件交集仅 `backend/app/api/v1/permissions.py`（M，207 WIP 已有改动）→ 采用最小增量 Edit，不整文件重写。
