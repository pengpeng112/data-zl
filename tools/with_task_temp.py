#!/usr/bin/env python3
"""Run a command with a private temporary directory and clean it on exit."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--system-temp", action="store_true", help="use the OS temp directory")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="command and its arguments")
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("provide a command after --")

    try:
        if args.system_temp:
            parent = Path(tempfile.gettempdir()).resolve(strict=True)
        else:
            parent = REPO / "_scratch"
            parent.mkdir(exist_ok=True)
            if parent.resolve(strict=True) != parent:
                parser.error("_scratch must resolve inside the repository at its original path")

        with tempfile.TemporaryDirectory(prefix="data-asset-task-", dir=parent) as task_temp:
            env = os.environ.copy()
            env.update(TEMP=task_temp, TMP=task_temp, TMPDIR=task_temp, DATA_ASSET_TASK_TEMP=task_temp)
            return subprocess.run(command, env=env).returncode
    except KeyboardInterrupt:
        return 130
    except OSError as exc:
        print(f"with_task_temp: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
