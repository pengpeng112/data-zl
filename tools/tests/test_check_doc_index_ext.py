# -*- coding: utf-8 -*-
"""round-10 扩展检查测试：exports 编号 / INDEX 断链 / 编号-标题一致性 / archive 子目录。

纯逻辑（tmp fixture），不依赖仓库现状。运行：backend/.venv pytest 本文件。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check_doc_index import (  # noqa: E402
    check_exports_numbering,
    check_index_links,
    check_number_title,
    extract_index_link_targets,
    scan_archive_outdirs,
)
import check_doc_index as cdi  # noqa: E402


@pytest.fixture()
def repo(tmp_path):
    (tmp_path / "取数" / "exports").mkdir(parents=True)
    return tmp_path


def mk(d: Path, name: str):
    p = d / name
    p.mkdir(exist_ok=True)
    (p / "README.md").write_text("# x", encoding="utf-8")
    return p


class TestExportsNumbering:
    def test_numbered_ok(self, repo):
        mk(repo / "取数/exports", "1、医保")
        mk(repo / "取数/exports", "3、移动护理")
        f, note = check_exports_numbering(repo)
        assert [x["code"] for x in f] == ["exports_gap"] and f[0]["severity"] == "info"
        assert "仅本机" in note

    def test_unnumbered_error(self, repo):
        mk(repo / "取数/exports", "20260730某某")
        f, _ = check_exports_numbering(repo)
        assert any(x["code"] == "exports_unnumbered" and x["severity"] == "error" for x in f)

    def test_template_whitelisted(self, repo):
        mk(repo / "取数/exports", "_templates")
        f, _ = check_exports_numbering(repo)
        assert f == []

    def test_missing_exports_dir(self, tmp_path):
        f, note = check_exports_numbering(tmp_path)
        assert f == [] and "跳过" in note


class TestIndexLinks:
    def test_broken_link_warn(self, repo):
        (repo / "INDEX.md").write_text("取数 → `取数/START_HERE.md`\n坏链 → `不存在/xx.md`", encoding="utf-8")
        (repo / "取数/START_HERE.md").parent.mkdir(exist_ok=True)
        (repo / "取数/START_HERE.md").write_text("x", encoding="utf-8")
        f = check_index_links(repo)
        assert len(f) == 1 and f[0]["code"] == "index_broken_link" and f[0]["severity"] == "warn"

    def test_table_second_column(self, repo):
        (repo / "INDEX.md").write_text(
            "## 想做 X → 读 Y\n\n"
            "| 想做什么 | 去哪里 |\n"
            "|---|---|\n"
            "| 安全 | `AGENTS.md`（根） |\n"
            "| 脚本 | `tools/.cache/repo_manifest.json`（本地缓存，`python tools/build_repo_manifest.py` 重生成） |\n"
            "| 坏链 | `不存在/xx.md` |\n",
            encoding="utf-8",
        )
        (repo / "AGENTS.md").write_text("x", encoding="utf-8")
        targets = extract_index_link_targets((repo / "INDEX.md").read_text(encoding="utf-8"))
        assert "python tools/build_repo_manifest.py" not in targets
        f = check_index_links(repo)
        codes = {(x["code"], x["severity"], x["detail"].split("：")[-1]) for x in f}
        assert ("index_broken_link", "warn", "不存在/xx.md") in codes
        assert ("index_cache_missing", "info", "tools/.cache/repo_manifest.json") in codes
        assert not any(x["code"] == "index_broken_link" and "build_repo_manifest" in x["detail"] for x in f)

    def test_no_index_ok(self, repo):
        assert check_index_links(repo) == []

    def test_real_index_routing_no_warn(self):
        repo = Path(__file__).resolve().parents[2]
        idx = repo / "INDEX.md"
        if not idx.is_file():
            pytest.skip("仓库无 INDEX.md")
        targets = extract_index_link_targets(idx.read_text(encoding="utf-8"))
        assert "AGENTS.md" in targets
        assert any(t.endswith("README.md") for t in targets)
        warns = [x for x in check_index_links(repo) if x["severity"] == "warn"]
        assert warns == [], warns


class TestNumberTitle:
    def test_mismatch_warn(self, tmp_path):
        (tmp_path / "187_多任务取数会话纪要与挂起事项.md").write_text(
            "# 150、多任务取数会话纪要\n正文", encoding="utf-8")
        state = {"body": {187: ["187_多任务取数会话纪要与挂起事项.md"]}}
        f = check_number_title(tmp_path, state)
        assert len(f) == 1 and f[0]["code"] == "number_title_mismatch"

    def test_match_ok(self, tmp_path):
        (tmp_path / "150_取数.md").write_text("# 150、取数纪要\n正文", encoding="utf-8")
        state = {"body": {150: ["150_取数.md"]}}
        assert check_number_title(tmp_path, state) == []


class TestArchiveSubdirs:
    def test_scan(self, tmp_path):
        (tmp_path / "_archive/output_r99").mkdir(parents=True)
        assert scan_archive_outdirs(tmp_path) == ["output_r99"]
        assert scan_archive_outdirs(tmp_path / "_archive") == []


def test_exports_regex_accepts_fullwidth():
    assert cdi.EXPORTS_TASK.match("14、市场监督管理费用明细").group(1) == "14"
    assert cdi.EXPORTS_TASK.match("20260730市场") is None


def test_year_prefix_exempt(tmp_path):
    (tmp_path / "160_2026新取得职称.md").write_text("# 2026新取得职称人员…执行包\n正文", encoding="utf-8")
    state = {"body": {160: ["160_2026新取得职称.md"]}}
    assert check_number_title(tmp_path, state) == []


# ---------- round-215 Day2-S0：外迁白名单 MIGRATED_EXTERNAL_WHITELIST ----------

def codes(report: dict, *sev: str) -> list[str]:
    return [f["code"] for f in report["findings"] if f["severity"] in sev]


def _migrated_pkg(tmp_path: Path, readme_nums: tuple[int, ...]) -> Path:
    """微型包：README 反引号登记编号但主目录/_archive 均无文件。"""
    pkg = tmp_path / "开发起步包"
    pkg.mkdir()
    body = "# 目录\n\n## 证据链\n\n| 编号 | 状态 | 用途 |\n|---|---|---|\n"
    for n in readme_nums:
        body += f"| `189_外迁计划.md` | 已外迁 | 外迁测试 {n} |\n" if n == 189 else ""
        body += f"| 外迁编号 {n}（{n}_外迁文档.md） | 已外迁 | 外迁测试 |\n" if n != 189 else ""
    (pkg / "README.md").write_text(body, encoding="utf-8")
    (pkg / "_archive").mkdir()
    return pkg


class TestMigratedExternalWhitelist:
    """外迁白名单：登记外迁编号→info；未登记幽灵→error；目标不可用→待验证不伪装。"""

    def test_whitelisted_migrated_is_info(self, tmp_path, monkeypatch):
        pkg = _migrated_pkg(tmp_path, (189,))
        monkeypatch.setattr(cdi, "MIGRATED_EXTERNAL_ROOT", str(tmp_path / "ext_root"))
        ext = tmp_path / "ext_root" / cdi.MIGRATED_EXTERNAL_DIR
        ext.mkdir(parents=True)
        for f in cdi.MIGRATED_EXTERNAL_WHITELIST[189]["external_files"]:
            (ext / f).write_text("外部正文", encoding="utf-8")
        report = cdi.run_checks(pkg)
        assert "ghost" not in codes(report, "error", "warn")
        codes_all = [f["code"] for f in report["findings"] if f["num"] == 189]
        assert "ghost_migrated_external" in codes_all
        sec = report["migrated_external"]["numbers"][189]
        assert sec["verify_status"] == "verified_local"

    def test_unregistered_ghost_still_error(self, tmp_path, monkeypatch):
        pkg = _migrated_pkg(tmp_path, (189,))
        # README 额外登记一个不在任何白名单的幽灵编号 999
        text = (pkg / "README.md").read_text(encoding="utf-8")
        text += "| `999_从未存在.md` | 当前 | 未登记幽灵 |\n"
        (pkg / "README.md").write_text(text, encoding="utf-8")
        monkeypatch.setattr(cdi, "MIGRATED_EXTERNAL_ROOT", str(tmp_path / "no_such_root"))
        report = cdi.run_checks(pkg)
        assert "ghost" in codes(report, "error")

    def test_external_missing_reports_unverified_not_verified(self, tmp_path, monkeypatch):
        pkg = _migrated_pkg(tmp_path, (218,))
        monkeypatch.setattr(cdi, "MIGRATED_EXTERNAL_ROOT", str(tmp_path / "no_such_root"))
        report = cdi.run_checks(pkg)
        sec = report["migrated_external"]["numbers"][218]
        assert sec["verify_status"] == "external_position_unverified"
        # 仍是 info（外迁登记成立），绝不伪装 verified
        assert "ghost" not in codes(report, "error", "warn")

    def test_partial_missing_marked(self, tmp_path, monkeypatch):
        pkg = _migrated_pkg(tmp_path, (191,))
        root = tmp_path / "ext_root"
        ext = root / cdi.MIGRATED_EXTERNAL_DIR
        ext.mkdir(parents=True)
        # 只放第一个文件，缺第二个（_结果.json）
        (ext / cdi.MIGRATED_EXTERNAL_WHITELIST[191]["external_files"][0]).write_text("x", encoding="utf-8")
        monkeypatch.setattr(cdi, "MIGRATED_EXTERNAL_ROOT", str(root))
        report = cdi.run_checks(pkg)
        sec = report["migrated_external"]["numbers"][191]
        assert sec["verify_status"].startswith("external_partial_missing:")


class TestExportsGovernance:
    """exports 重号检出、45+ 目录清洁与分层告警、--next-export 助手。"""

    def test_duplicate_legacy_info_vs_new_error(self, repo):
        mk(repo / "取数/exports", "40、任务A")
        mk(repo / "取数/exports", "40、任务B")
        mk(repo / "取数/exports", "45、新任务A")
        mk(repo / "取数/exports", "45、新任务B")
        f, _ = check_exports_numbering(repo)
        assert any(x["code"] == "exports_duplicate_num_legacy" and x["severity"] == "info" and x["num"] == 40 for x in f)
        assert any(x["code"] == "exports_duplicate_num" and x["severity"] == "error" and x["num"] == 45 for x in f)

    def test_new_export_hygiene_warns(self, repo):
        d = repo / "取数/exports/45、混放缺说明"
        d.mkdir()
        (d / "~$锁文件.xlsx").write_text("x", encoding="utf-8")
        (d / "交付结果.xlsx").write_text("x", encoding="utf-8")
        (d / "_run.py").write_text("x", encoding="utf-8")
        for i in range(4):
            (d / f"_step_{i}.json").write_text("{}", encoding="utf-8")
        f, _ = check_exports_numbering(repo)
        codes_warn = {x["code"] for x in f if x["severity"] == "warn" and x["num"] == 45}
        assert {"exports_office_lock", "exports_missing_doc", "exports_root_mixed_temp"} <= codes_warn

    def test_new_export_layered_zero_warns(self, repo):
        d = repo / "取数/exports/45、规范分层任务"
        for sub in ("01_对外交付", "02_SQL与口径", "03_原始与过程"):
            (d / sub).mkdir(parents=True)
        (d / "01_对外交付/结果.xlsx").write_text("x", encoding="utf-8")
        (d / "01_对外交付/说明.md").write_text("# x", encoding="utf-8")
        (d / "02_SQL与口径/取数SQL.sql").write_text("SELECT 1 FROM DUAL;", encoding="utf-8")
        (d / "03_原始与过程/_run.py").write_text("x", encoding="utf-8")
        (d / "03_原始与过程/_raw.json").write_text("{}", encoding="utf-8")
        (d / "03_原始与过程/需求原件.xlsx").write_text("x", encoding="utf-8")
        f, _ = check_exports_numbering(repo)
        assert [x for x in f if x["severity"] in ("error", "warn")] == []

    def test_next_export_helper(self, repo, capsys, monkeypatch):
        mk(repo / "取数/exports", "40、任务A")
        mk(repo / "取数/exports", "40、任务B")
        mk(repo / "取数/exports", "44、现最大")
        info = cdi.next_export_number(repo)
        assert info["exists"] is True
        assert info["max_num"] == 44 and info["next_num"] == 45
        assert 40 in info["duplicates"]
        monkeypatch.setattr(cdi, "__file__", str(repo / "tools/check_doc_index.py"))
        rc = cdi.main(["--next-export"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "44" in out and "45" in out
