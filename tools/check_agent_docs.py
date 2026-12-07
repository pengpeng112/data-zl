"""Validate relative Markdown links and byte sizes across agent-facing & repo entrypoint docs."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

DEFAULT_ENTRY_DOCS: tuple[str, ...] = (
    "AGENTS.md",
    "INDEX.md",
    "CLAUDE.md",
    "backend/AGENTS.md",
    "frontend/AGENTS.md",
    "backend/README.md",
    "frontend/README.md",
    "GIT_SETUP.md",
)

LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")
SKIP_SCHEMES = ("http://", "https://", "mailto:", "file://")


def strip_fenced_code_blocks(text: str) -> str:
    """Blank out fenced code block lines while preserving line numbers."""
    out: list[str] = []
    in_fence = False
    for line in text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            out.append("")
        elif in_fence:
            out.append("")
        else:
            out.append(line)
    return "\n".join(out)


def check_doc_links(doc_paths: list[Path], repo_root: Path = REPO_ROOT) -> list[dict[str, Any]]:
    """Return a list of broken relative Markdown link records across doc_paths."""
    broken: list[dict[str, Any]] = []
    for doc_path in doc_paths:
        if not doc_path.exists():
            broken.append(
                {
                    "source": doc_path.relative_to(repo_root).as_posix() if doc_path.is_relative_to(repo_root) else str(doc_path),
                    "line": 0,
                    "target": "<missing-source-doc>",
                    "resolved": str(doc_path),
                }
            )
            continue
        cleaned = strip_fenced_code_blocks(doc_path.read_text(encoding="utf-8-sig"))
        for lineno, line in enumerate(cleaned.splitlines(), start=1):
            for match in LINK_RE.finditer(line):
                raw_target = match.group(1).strip().strip("<>")
                if not raw_target or raw_target.startswith("#"):
                    continue
                if any(raw_target.lower().startswith(scheme) for scheme in SKIP_SCHEMES):
                    continue
                if any(ch in raw_target for ch in ("{", "}", "<", ">", "*")):
                    continue
                target_path_part = raw_target.split("#", 1)[0].strip()
                if not target_path_part:
                    continue
                resolved = (doc_path.parent / target_path_part).resolve()
                if not resolved.exists():
                    broken.append(
                        {
                            "source": doc_path.relative_to(repo_root).as_posix() if doc_path.is_relative_to(repo_root) else str(doc_path),
                            "line": lineno,
                            "target": raw_target,
                            "resolved": str(resolved),
                        }
                    )
    return broken


def collect_target_docs(repo_root: Path = REPO_ROOT) -> list[Path]:
    """Return entrypoint docs + active .agents/skills/*/SKILL.md files."""
    docs: list[Path] = [repo_root / rel for rel in DEFAULT_ENTRY_DOCS if (repo_root / rel).exists()]
    skills_dir = repo_root / ".agents" / "skills"
    if skills_dir.exists():
        docs.extend(sorted(skills_dir.glob("*/SKILL.md")))
    return docs


def measure_doc_sizes(doc_paths: list[Path], repo_root: Path = REPO_ROOT) -> dict[str, int]:
    """Return UTF-8 byte sizes keyed by repo-relative POSIX path."""
    sizes: dict[str, int] = {}
    for p in doc_paths:
        rel = p.relative_to(repo_root).as_posix() if p.is_relative_to(repo_root) else str(p)
        sizes[rel] = p.stat().st_size if p.exists() else 0
    return sizes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check agent-facing Markdown links and byte budgets.")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--max-agents-bytes", type=int, default=None, help="Fail if root AGENTS.md exceeds N bytes.")
    parser.add_argument("--json", action="store_true", help="Emit JSON summary.")
    args = parser.parse_args(argv)

    repo_root = args.repo_root.resolve()
    docs = collect_target_docs(repo_root)
    broken = check_doc_links(docs, repo_root=repo_root)
    sizes = measure_doc_sizes(docs, repo_root=repo_root)

    budget_errors: list[str] = []
    if args.max_agents_bytes is not None:
        agents_bytes = sizes.get("AGENTS.md", 0)
        if agents_bytes > args.max_agents_bytes:
            budget_errors.append(f"AGENTS.md is {agents_bytes} bytes > max {args.max_agents_bytes}")

    ok = len(broken) == 0 and len(budget_errors) == 0
    payload = {
        "ok": ok,
        "checked_docs": len(docs),
        "total_bytes": sum(sizes.values()),
        "broken_links": broken,
        "budget_errors": budget_errors,
        "sizes": sizes,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"checked_docs={len(docs)} total_bytes={payload['total_bytes']} broken_links={len(broken)}")
        for item in broken:
            print(f"  BROKEN {item['source']}:{item['line']} -> {item['target']}")
        for err in budget_errors:
            print(f"  BUDGET {err}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
