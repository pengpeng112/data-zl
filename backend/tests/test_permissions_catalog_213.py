"""213 F04：权限目录显示名契约（纯逻辑，无数据库依赖）。

背景：本轮仅将两个 name_cn 显示名中的内部测试编号（QA ST-016/ST-019）与
默认角色注释去除，改为正常中文名称。资源码、默认权限、目录计数、API 路径
全部不得变化。本测试固化该契约。
"""
from app.api.v1.permissions import (
    RESOURCE_CATALOG,
    ROLE_DEFAULT_PERMISSIONS,
)


def test_catalog_count_unchanged_133():
    assert len(RESOURCE_CATALOG) == 133


def test_fixed_display_names_are_clean_chinese():
    by_code = {r["code"]: r for r in RESOURCE_CATALOG}
    assert by_code["govern.config.manage"]["name_cn"] == "治理枚举配置管理"
    assert by_code["asset.admin.manage"]["name_cn"] == "治理后台数据维护"
    for r in RESOURCE_CATALOG:
        name = r["name_cn"]
        assert "QA ST-" not in name, r["code"]
        assert "默认仅" not in name, r["code"]


def test_resource_codes_and_defaults_unchanged():
    codes = [r["code"] for r in RESOURCE_CATALOG]
    # 三个治理入口资源码保持原样（仅显示名变化）
    for c in (
        "govern.executor.manage",
        "govern.config.manage",
        "asset.admin.manage",
    ):
        assert c in codes
    # platform_admin 默认权限仍是全目录资源码
    assert ROLE_DEFAULT_PERMISSIONS["platform_admin"] == codes
    # 关键业务资源码抽查（目录主体未被动过）
    for c in (
        "identity",
        "identity.role.manage",
        "ops.sql.view",
        "metadata.change.view",
    ):
        assert c in codes
