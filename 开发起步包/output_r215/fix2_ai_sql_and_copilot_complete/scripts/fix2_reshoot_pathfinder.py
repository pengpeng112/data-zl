# -*- coding: utf-8 -*-
"""FIX2 补拍 03/10（精准双表关联寻径器 2 跳结果）。

首次实拍时这两张因后端 dispatch 端点存量 Bug（effective_permission_scope 缺
db 参数 → 500；platform_admin:* 通配未放行 → 403）失败。两处修复 + 回归测试
（test_f2_28/29）后，重启 uvicorn 载入新代码，仅补拍这两张，其余 10 张不变。
"""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import fix2_screens as fs  # noqa: E402


def main() -> None:
    results = {}
    plan = [(fs.s_pathfinder_result, "03_pathfinder_2hops")]
    plan_small = [(fs.s_pathfinder_result, "10_pathfinder_2hops")]
    with sync_playwright() as p:
        fs.run_viewport(p, 1600, 900, plan, results)
        fs.run_viewport(p, 1366, 768, plan_small, results)
    print(json.dumps({"shots": results}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
