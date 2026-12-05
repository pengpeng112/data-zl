# -*- coding: utf-8 -*-
"""PKG-POLISH-2 S5：安全分域 Git 提审计划生成器（只读分析，绝不改仓库状态）。

从 git status 只读推导「Day1~Polish2 纯本周期前后端与工具文件」的精确清单，
执行四重护栏校验后生成 safe_git_staging_plan.ps1：
  ① 零 .env / 凭据文件（路径黑名单 + 文本内容模式扫描）；
  ② 零患者数据（18 位身份证模式扫描；取数/exports/_scratch/artifacts 一律排除）；
  ③ 零他人保护域误改（13 个保护文件不得入清单，且须与 HEAD 一致）；
  ④ 清单仅限本周期域（backend/frontend/tools + output_r215 证据），
     共享根文档（AGENTS/INDEX/55/README 等）单列"待人工确认"，不自动暂存。

生成物：safe_git_staging_plan.ps1（默认 dry-run 只打印；-ExecuteStageOnly 才
逐文件 git add -- <path>；脚本内绝无 commit/push）。
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent.parent / "safe_git_staging_plan.ps1"

# 13 保护文件（tools/dev_env.sh OTHER_DOMAIN_FILES，须逐字一致）
PROTECTED = [
    "frontend/src/layout/index.vue",
    "frontend/src/layout/components/lay-content/index.vue",
    "frontend/src/layout/components/lay-setting/index.vue",
    "frontend/src/layout/hooks/useDataThemeChange.ts",
    "frontend/src/layout/hooks/useTag.ts",
    "frontend/src/store/modules/app.ts",
    "frontend/src/layout/captureMode.ts",
    "frontend/tests/competitionCaptureMode.test.ts",
    "tools/capture_ai_patrol_gif.py",
    "tools/capture_competition_ai_demos.py",
    "tools/capture_competition_screens.py",
    "tools/capture_four_governance_screens.py",
    "tools/capture_governance_gifs.py",
]

# 本周期自动暂存域（前缀白名单）
ALLOW_PREFIXES = [
    "backend/app/", "backend/tests/",
    "frontend/src/", "frontend/tests/", "frontend/build/",
    "tools/",
    "开发起步包/output_r215/",
]

# 共享根文档/他域：改动存在但需人工确认，绝不自动暂存
REVIEW_SEPARATELY_PREFIXES = [
    "AGENTS.md", "INDEX.md", "README.md", "开发起步包/README.md",
    "开发起步包/55_", "开发起步包/213_", "开发起步包/187_",
    "三仓库互通地图.md", "取数/START_HERE.md", "开发起步包/HIS问题表映射.csv",
    "tools/dev_env.sh",
]

# 硬排除：环境/凭据/临时/日志/构建产物/他包证据
HARD_EXCLUDE = re.compile(
    r"(\.env($|[./])|id_ed25519|\.pem$|\.key$|_secret|credential|密码|\.log$|"
    r"^_scratch/|^artifacts/|^backend/logs/|_pid$|\.pid$|^node_modules/|"
    r"^frontend/dist/|^取数/exports/|^开发起步包/output_r2(13|14|16|17|20|12)/|/__pycache__/)",
    re.I,
)

CRED_PATTERNS = [
    re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"(?i)(password|passwd|secret|api_key|apikey)\s*[:=]\s*['\"][^'\"\s]{8,}"),
    re.compile(r"(?i)\b[Jj]dbc:\w+://[^\s]*[/:][^\s@/]{2,}@[^\s]+"),
    re.compile(r"(?i)(postgres(ql)?|oracle|mysql) (\+)?[a-z]*:?//\S+:\S+@"),
]
ID_CARD = re.compile(r"\b\d{6}(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}[\dXx]\b")
PHONE = re.compile(r"\b1[3-9]\d{9}\b")


def git(args: list[str]) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                          text=True, encoding="utf-8", errors="replace").stdout


def changed_files() -> list[tuple[str, str]]:
    """(status_code, path)，untracked 目录展开为文件。"""
    out = []
    for line in git(["status", "--porcelain"]).splitlines():
        if not line.strip():
            continue
        code, path = line[:2].strip() or "??", line[3:].strip().strip('"')
        if code == "??":
            p = ROOT / path
            if p.is_dir():
                out.extend(("??", str(f.relative_to(ROOT)).replace("\\", "/"))
                           for f in p.rglob("*") if f.is_file())
            else:
                out.append(("??", path))
        else:
            out.append((code, path))
    return out


def scan_content(path: str) -> list[str]:
    p = ROOT / path
    hits = []
    try:
        if p.stat().st_size > 2_000_000:
            return ["[skip-scan>2MB]"]
        text = p.read_text(encoding="utf-8", errors="ignore")
    except Exception as exc:
        return [f"[unreadable:{type(exc).__name__}]"]
    for pat in CRED_PATTERNS:
        m = pat.search(text)
        if m:
            hits.append(f"credential_like:{m.group(0)[:40]}")
    if ID_CARD.search(text):
        hits.append("cn_id_card_like")
    if PHONE.search(text):
        hits.append("cn_mobile_like")
    return hits


def sha256(path: str) -> str:
    h = hashlib.sha256()
    try:
        (ROOT / path).open("rb")
        with (ROOT / path).open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 16), b""):
                h.update(chunk)
    except Exception:
        return "unreadable"
    return h.hexdigest()


def main() -> None:
    changes = changed_files()
    plan, separate, excluded, content_flags = [], [], [], {}

    for code, path in changes:
        norm = path.replace("\\", "/")
        if norm in PROTECTED:
            print(f"[FATAL] 保护文件出现在变更集: {norm}")
            sys.exit(2)
        if HARD_EXCLUDE.search(norm):
            excluded.append(norm)
            continue
        if any(norm == p or norm.startswith(p) for p in ALLOW_PREFIXES):
            hits = scan_content(norm)
            if hits:
                content_flags[norm] = hits
            plan.append(norm)
        elif any(norm == p or norm.startswith(p) for p in REVIEW_SEPARATELY_PREFIXES):
            separate.append(norm)
        else:
            excluded.append(norm)

    # 护栏①：保护文件与 HEAD 一致（零未提交改动）
    dirty_protected = [f for f in PROTECTED
                       if any(p == f for _, p in changes)]
    if dirty_protected:
        print(f"[FATAL] 保护文件存在未提交改动: {dirty_protected}")
        sys.exit(2)

    # 护栏②：内容扫描红旗文件移出自动暂存（列人工复核）
    flagged = sorted(content_flags)
    auto = [f for f in plan if f not in flagged]

    protected_manifest = {f: sha256(f) for f in PROTECTED}
    manifest = {f: sha256(f) for f in auto}

    ps1 = render_ps1(auto, separate, flagged, excluded, protected_manifest, manifest)
    OUT.write_text(ps1, encoding="utf-8-sig")
    print(f"[plan] auto_stage={len(auto)} review_separately={len(separate)} "
          f"content_flagged={len(flagged)} hard_excluded={len(excluded)}")
    print(f"[out] {OUT}")
    if flagged:
        print("[flagged-need-review]")
        for f, hits in sorted(content_flags.items()):
            print(f"  {f}: {hits}")


def render_ps1(auto, separate, flagged, excluded, protected_manifest, manifest):
    def ps_array(items):
        return ",\n".join(f"  '{i}'" for i in items) if items else "@()"

    return f"""# PKG-POLISH-2 安全分域 Git 提审脚本（由 generate_safe_staging_plan.py 只读生成）
# 用法：
#   powershell -File safe_git_staging_plan.ps1                # dry-run：只打印计划与校验，不改仓库
#   powershell -File safe_git_staging_plan.ps1 -ExecuteStageOnly  # 逐文件 git add -- <path>
# 铁律：本脚本绝不含 git commit / git push / git add -A / reset；暂存后由管理员人工审阅提交。
param([switch]$ExecuteStageOnly)

$ErrorActionPreference = 'Stop'
# ---- 域清单（Day1~Polish2 纯本周期前后端 + 工具 + output_r215 证据；内容扫描红旗项已剔除）----
$Files = @(
{ps_array(auto)}
)

# ---- 13 他人域保护文件（清单校验 + 当前 SHA256；出现即中止）----
$Protected = @(
{ps_array(PROTECTED)}
)
$ProtectedSha256 = @{{
{chr(10).join(f"  '{k}' = '{v}'" for k, v in protected_manifest.items())}
}}

# ---- 需人工确认后另行暂存的共享文档（本脚本不自动暂存）----
$ReviewSeparately = @(
{ps_array(separate)}
)
# ---- 内容扫描红旗（疑似凭据/身份证/手机号模式，已从自动清单剔除，逐项人工裁决）----
$ContentFlagged = @(
{ps_array(flagged)}
)
# ---- 硬排除（env/日志/临时/构建产物/他包证据，仅留档）----
$HardExcluded = @(
{ps_array(excluded)}
)

Write-Host '== PKG-POLISH-2 安全提审计划 =='
Write-Host ("auto_stage={{0}}  review_separately={{1}}  content_flagged={{2}}  hard_excluded={{3}}" -f $Files.Count, $ReviewSeparately.Count, $ContentFlagged.Count, $HardExcluded.Count)

# 护栏①：零 .env / 凭据路径
$bad = $Files | Where-Object {{ $_ -match '(\\.env($|[./])|id_ed25519|\\.pem$|\\.key$|_secret|credential)' }}
if ($bad) {{ Write-Host "[ABORT] 清单含凭据类路径：" $bad; exit 2 }} else {{ Write-Host '[PASS] 零 .env / 凭据路径' }}

# 护栏②：零患者数据导出目录
$bad2 = $Files | Where-Object {{ $_ -match '^(_scratch|artifacts|取数/exports|frontend/dist)/' }}
if ($bad2) {{ Write-Host "[ABORT] 清单含数据/临时目录：" $bad2; exit 2 }} else {{ Write-Host '[PASS] 零患者数据/临时/构建产物目录' }}

# 护栏③：保护文件零交集且工作区零改动
$overlap = $Files | Where-Object {{ $Protected -contains $_ }}
if ($overlap) {{ Write-Host "[ABORT] 清单与保护域交集：" $overlap; exit 2 }}
$dirty = @()
foreach ($p in $Protected) {{ $s = git status --short -- $p; if ($s) {{ $dirty += $p }} }}
if ($dirty) {{ Write-Host "[ABORT] 保护文件存在未提交改动：" $dirty; exit 2 }} else {{ Write-Host '[PASS] 13 保护文件零交集、零未提交改动' }}

# 护栏④：清单文件必须真实存在（防陈旧计划）
$missing = $Files | Where-Object {{ -not (Test-Path $_) }}
if ($missing) {{ Write-Host "[ABORT] 清单文件不存在：" $missing; exit 2 }} else {{ Write-Host '[PASS] 清单文件全部存在' }}

Write-Host ''
Write-Host '-- 待自动暂存清单（前 30 条预览）--'
$Files | Select-Object -First 30 | ForEach-Object {{ Write-Host "  " $_ }}
if ($Files.Count -gt 30) {{ Write-Host ("  ... 共 {{0}} 条" -f $Files.Count) }}
Write-Host '-- 共享文档（需人工确认后另行暂存）--'
$ReviewSeparately | ForEach-Object {{ Write-Host "  [review] " $_ }}
Write-Host '-- 内容红旗（人工裁决）--'
$ContentFlagged | ForEach-Object {{ Write-Host "  [flag] " $_ }}

if (-not $ExecuteStageOnly) {{
  Write-Host ''
  Write-Host '[DRY-RUN] 未执行任何 git 写操作；加 -ExecuteStageOnly 才逐文件暂存。'
  exit 0
}}

Write-Host ''
Write-Host '== ExecuteStageOnly：逐文件 git add（无 add -A / 无 commit / 无 push）=='
$ok = 0
foreach ($f in $Files) {{
  git add -- $f
  if ($LASTEXITCODE -ne 0) {{ Write-Host "[FAIL] git add 失败：$f"; exit 3 }}
  $ok++
}}
Write-Host ("[DONE] 已暂存 {{0}} 个文件。请管理员 git status 复核后自行决定提交。" -f $ok)
Write-Host '提示：保护文件 SHA256 基线见本文件 $ProtectedSha256；提交前可再核验。'
"""


if __name__ == "__main__":
    main()
