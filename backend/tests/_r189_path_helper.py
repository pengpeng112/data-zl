"""三甲 output_r189 执行包外迁路径解析（PKG-FIX-3 S2）。

2026-11-04 起 output_r189 整树随三甲复审独立工作区外迁（根 AGENTS.md
「三甲独立工作区」节；tools/check_doc_index.py MIGRATED_EXTERNAL_WHITELIST
同源登记）。测试按优先级解析真实根目录：

① 环境变量 ``SANJIA_OUTPUT_R189_DIR``（显式覆盖，CI/其他机器用）；
② 仓内原路径 ``<repo>/开发起步包/output_r189``（未外迁环境保持旧行为）；
③ 本机已登记外迁路径（E 盘三甲独立工作区 governance/output_r189）。

三处均不存在时返回 None；测试模块应在导入期调用
:func:`skip_if_r189_missing` 优雅跳过（allow_module_level），
绝不在收集期崩溃，也不冒充通过。
"""

from __future__ import annotations

import os
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_REPO_LEGACY_DIR = _REPO_ROOT / "开发起步包" / "output_r189"
_REGISTERED_EXTERNAL_DIR = Path(
    "E:/三甲复审/6、数管中心三甲数据上报/三甲复审数据接口规范+值域2.3"
    "/governance/output_r189"
)

# r189-20261015-upload-audit 执行包子目录（种子包/CLI --config 共用）
AUDIT_DIR_NAME = "r189-20261015-upload-audit"
PACKAGE_SUBDIR = (
    Path(AUDIT_DIR_NAME) / "daily_t1_20261015" / "python_datax_execution_20261019"
)


def resolve_r189_root() -> Path | None:
    """按 ①env → ②仓内原路径 → ③本机外迁路径 解析；均无返回 None。"""
    env_dir = (os.environ.get("SANJIA_OUTPUT_R189_DIR") or "").strip()
    candidates: list[Path] = []
    if env_dir:
        candidates.append(Path(env_dir))
    candidates.append(_REPO_LEGACY_DIR)
    candidates.append(_REGISTERED_EXTERNAL_DIR)
    for cand in candidates:
        if cand.is_dir():
            return cand
    return None


def skip_if_r189_missing() -> None:
    """output_r189 不在当前机器时模块级跳过（不炸收集、不冒充通过）。"""
    if resolve_r189_root() is None:
        import pytest

        pytest.skip(
            "三甲独立工作区 output_r189 外迁产物不在当前机器"
            "（可用 SANJIA_OUTPUT_R189_DIR 指定）",
            allow_module_level=True,
        )


def package_dir() -> Path:
    """返回 python_datax_execution_20261019 执行包目录（调用方须先确保存在）。"""
    root = resolve_r189_root()
    if root is None:
        raise RuntimeError(
            "output_r189 外迁产物不在当前机器；应先调用 skip_if_r189_missing()"
        )
    return root / PACKAGE_SUBDIR
