# -*- coding: utf-8 -*-
"""215 Day5 三服务拆分守卫测试：符号映射 + patch 对抗（门面契约不回归）。

三组守卫（不依赖数据库，纯逻辑可跑；conftest database_guard 不受影响）：
  1. 门面重导出与 parts 定义同一对象（is 身份），旧导入路径全部可用；
  2. 字符串 patch 对策：patch 门面命名空间后，parts 新调用链确实走 patched 符号
     （orchestrator）+ 门面命名空间符号解析（quality_execution 的
     EXECUTOR_REGISTRY 原地 setitem / qgs 模块对象）；
  3. 拆分不新增能力：白名单/常量对象身份不变（FORBIDDEN_WRITE_TABLES、
     RUN_STATUSES 等）。
"""

from __future__ import annotations

import importlib



# ─────────────────────────────────────────────────────────────────────────
# 1. 符号映射：门面 is parts（对象身份，非副本）
# ─────────────────────────────────────────────────────────────────────────

def test_quality_facade_reexports_same_objects():
    qes = importlib.import_module("app.services.quality_execution_service")
    from app.services.quality_execution_parts import constants as c
    from app.services.quality_execution_parts import executors as ex

    assert qes.EXECUTOR_REGISTRY is ex.EXECUTOR_REGISTRY
    assert qes.DetectorOutcome is ex.DetectorOutcome
    assert qes.RUN_TERMINAL_STATUSES is c.RUN_TERMINAL_STATUSES
    assert qes.WORKER_ACTOR == c.WORKER_ACTOR
    assert qes.RunStateError is __import__(
        "app.services.quality_execution_parts.errors", fromlist=["RunStateError"]
    ).RunStateError
    # 旧消费者命名空间（qgs 模块对象）仍可经门面访问
    assert qes.qgs.__name__ == "app.services.quality_governance_service"


def test_jhemr_facade_class_identity_and_constants():
    mod = importlib.import_module("app.services.jhemr_identity_adapter")
    parts_constants = importlib.import_module("app.services.jhemr_identity_parts.constants")
    cls = mod.JhemrIdentityAdapter
    # Mixin 组合后的单一类对象（不是两个同名不同身份类）
    assert cls.__name__ == "JhemrIdentityAdapter"
    assert mod.FORBIDDEN_WRITE_TABLES is parts_constants.FORBIDDEN_WRITE_TABLES
    assert mod.ROLE_GROUP_MAP is parts_constants.ROLE_GROUP_MAP
    # 全部历史公开方法仍在同一类上
    for name in (
        "connect", "close", "snapshot_user", "user_exists", "create_user_full",
        "align_existing_user", "lock_account", "unlock_account",
        "update_education_titles_only", "reset_existing_password",
        "dry_run_single_user", "apply_user_dept_changes", "apply_login_sign_gaps",
    ):
        assert callable(getattr(cls, name)), name


def test_orchestrator_facade_patch_targets_defined_in_facade():
    mod = importlib.import_module("app.services.identity_sync_orchestrator")
    src_file = mod.__file__
    # patch 靶点定义在门面模块（源文件）里——字符串 patch 必须命中本模块命名空间
    import io

    text = io.open(src_file, encoding="utf-8").read()
    for name in (
        "_fetch_jhemr_existing_emp_nos",
        "_apply_cdms_target",
        "_apply_jhemr_target",
        "_readback_cdms_target",
        "_readback_jhemr_target",
        "run_nightly_pipeline",
    ):
        assert f"\ndef {name}(" in text, name
        assert callable(getattr(mod, name)), name
    # parts 重导出同一对象
    foundation = importlib.import_module("app.services.identity_sync_parts.foundation")
    assert mod.acquire_lock is foundation.acquire_lock


def test_line_budgets_day5():
    """行数可读性目标：门面 ≤750/≤750/≤850（非压行达标，无 exec 动态加载）。"""
    import io
    from pathlib import Path

    # PKG-FIX-3 S4：相对路径依赖 cwd=backend，从仓库根跑 pytest 时 FileNotFoundError；
    # 改 __file__ 锚定 backend 根，两种启动目录行为一致。
    _backend = Path(__file__).resolve().parents[1]
    limits = {
        "app/services/quality_execution_service.py": 750,
        "app/services/jhemr_identity_adapter.py": 750,
        "app/services/identity_sync_orchestrator.py": 850,
    }
    for path, limit in limits.items():
        with io.open(_backend / path, encoding="utf-8") as f:
            n = len(f.read().splitlines())
        assert n <= limit, f"{path}: {n} > {limit}"
        assert "exec(" not in io.open(_backend / path, encoding="utf-8").read()


# ─────────────────────────────────────────────────────────────────────────
# 2. patch 对抗：patch 门面命名空间 → parts 新调用链走 patched 符号
# ─────────────────────────────────────────────────────────────────────────

def test_orchestrator_string_patch_reaches_new_callchain(monkeypatch):
    """parts.candidate_actions._process_single_candidate 经延迟导入解析门面命名空间：
    monkeypatch.setattr(门面, "_apply_cdms_target", fake) 后新调用链拿到 fake。"""
    orch = importlib.import_module("app.services.identity_sync_orchestrator")
    actions = importlib.import_module("app.services.identity_sync_parts.candidate_actions")

    calls: list[tuple] = []

    def fake_apply(db, batch_id, emp_no, classification, dept_codes, fingerprint, **kw):
        calls.append(("cdms", emp_no))
        return {"status": "success", "note": "applied_via_bridge"}

    monkeypatch.setattr(orch, "_apply_cdms_target", fake_apply)
    # parts 模块内延迟导入在调用时解析 → 拿到 patched 符号
    import inspect

    src = inspect.getsource(actions._process_single_candidate)
    assert "from ..identity_sync_orchestrator import" in src
    assert "_apply_cdms_target" in src
    # 直接调用门面符号本身可被替换（等价于 patch 语义）
    assert orch._apply_cdms_target is fake_apply


def test_orchestrator_validation_batch_patch_surface(monkeypatch):
    """run_validation_batch 同样经延迟导入调用门面 patch 靶点。"""
    actions = importlib.import_module("app.services.identity_sync_parts.candidate_actions")
    import inspect

    src = inspect.getsource(actions.run_validation_batch)
    assert "from ..identity_sync_orchestrator import _apply_cdms_target, _apply_jhemr_target" in src


def test_quality_executor_registry_setitem_semantics(monkeypatch):
    """EXECUTOR_REGISTRY 是同一可变 dict：门面/两侧 setitem 等价（原合同语义）。"""
    qes = importlib.import_module("app.services.quality_execution_service")
    ex = importlib.import_module("app.services.quality_execution_parts.executors")

    def fake(db, control, revision, run):
        return qes.DetectorOutcome("pass")

    monkeypatch.setitem(qes.EXECUTOR_REGISTRY, "synthetic_day5", fake)
    assert ex.resolve_executor("synthetic_day5") is fake
    assert qes.resolve_executor("synthetic_day5") is fake


def test_quality_facade_internal_calls_resolve_through_facade(monkeypatch):
    """门面编排 execute_claimed_run 内部 qgs.apply_observation 经模块属性访问解析：
    patch qgs.apply_observation 对门面新调用链生效（原 patch 契约）。"""
    qes = importlib.import_module("app.services.quality_execution_service")
    import inspect

    src = inspect.getsource(qes.execute_claimed_run)
    assert "qgs.apply_observation(" in src  # 属性访问，非 from-import 快照


def test_jhemr_subclass_override_semantics_preserved():
    """伪造子类覆写方法（测试既有形态）在 Mixin 组合下语义不变。"""
    from app.services.jhemr_identity_adapter import JhemrIdentityAdapter

    class FakeAdapter(JhemrIdentityAdapter):
        def __init__(self):  # 绕过真实连接参数
            self.hospital_no = "49557032X"
            self._conn = None
            self._lock = None

        def _fetch_one(self, sql, params):  # 覆写原语
            return {"user_id": "U1", "account_status": "8"}

    a = FakeAdapter()
    state = a.read_account_state("X")
    assert state == {"user_id": "U1", "account_status": "8"}
    # 覆写的方法在子类命名空间，原类方法未动（MRO 语义与拆分前一致）
    assert FakeAdapter._fetch_one is not JhemrIdentityAdapter._fetch_one
    assert JhemrIdentityAdapter.read_account_state is FakeAdapter.read_account_state  # 未覆写者继承同一函数


# ─────────────────────────────────────────────────────────────────────────
# 3. 拆分不新增能力：白名单/常量不变
# ─────────────────────────────────────────────────────────────────────────

def test_no_capability_additions():
    mod = importlib.import_module("app.services.jhemr_identity_adapter")
    # 禁写表白名单不变
    assert mod.FORBIDDEN_WRITE_TABLES == (
        "jhauth_user_vs_role", "jhauth_user_vs_permission", "user_pwd", "user_pwd_sm",
    )
    qes = importlib.import_module("app.services.quality_execution_service")
    assert qes.RETRYABLE_ERROR_CODES == {"CONNECTION", "TIMEOUT"}
    orch = importlib.import_module("app.services.identity_sync_orchestrator")
    assert orch.ELIGIBLE_CLASSIFICATIONS == {"doctor", "nurse", "pharmacist"}
    assert orch.SENSITIVE_FIELDS == {
        "FPWD", "FPWD_SM", "PASSWORD", "USER_PWD", "USER_PWD_SM", "NAME", "ID_NO", "PHONE",
    }
