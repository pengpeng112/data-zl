"""Pure-logic unit tests for tools/check_agent_docs.py and entrypoint link hygiene."""
from __future__ import annotations

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("check_agent_docs", REPO / "tools" / "check_agent_docs.py")
assert SPEC is not None and SPEC.loader is not None
cad = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cad)


def test_repo_entry_docs_have_no_broken_relative_links() -> None:
    """All entrypoint and skill docs currently tracked in the repo must have 0 broken relative links."""
    docs = cad.collect_target_docs(REPO)
    assert len(docs) >= 7
    broken = cad.check_doc_links(docs, repo_root=REPO)
    assert broken == [], f"Broken relative Markdown links found: {broken}"


def test_check_doc_links_detects_missing_target_and_ignores_code_blocks(tmp_path: Path) -> None:
    """Relative links inside prose are verified; links inside code fences or http URLs are ignored."""
    (tmp_path / "real.md").write_text("# Real\n", encoding="utf-8")
    doc = tmp_path / "README.md"
    doc.write_text(
        "\n".join(
            [
                "[ok](real.md#sec)",
                "[ext](https://example.com/nope)",
                "```markdown",
                "[ignored](does_not_exist.md)",
                "```",
                "[broken](missing_target.md)",
            ]
        ),
        encoding="utf-8",
    )
    broken = cad.check_doc_links([doc], repo_root=tmp_path)
    assert len(broken) == 1
    assert broken[0]["target"] == "missing_target.md"
    assert broken[0]["line"] == 6


def test_root_agents_within_byte_budget() -> None:
    """Root AGENTS.md must stay within the 9000-byte budget to prevent prompt bloat regressions."""
    size = (REPO / "AGENTS.md").stat().st_size
    assert size <= 9000
