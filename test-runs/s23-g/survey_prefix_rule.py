# Read-only: how exactly is the "AI:" commit prefix stated in the vault, and what invokes those templates?
# Prints only the lines that state the rule, plus file names and scheduled-task names. No card content.
import json
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
vault = Path(json.loads((Path.home() / ".em" / "config.json").read_text(encoding="utf-8"))["vault_path"])

print("=== lines that state the commit-message rule (per file) ===")
pat = re.compile(r"AI[:：]|提交信息|commit message|前缀", re.I)
for p in sorted(vault.rglob("*.md")):
    if ".git" in p.parts or p.stat().st_size > 400_000:
        continue
    lines = [ln.strip() for ln in p.read_text(encoding="utf-8", errors="replace").splitlines() if pat.search(ln)]
    if lines:
        print(f"\n{p.relative_to(vault).as_posix()}  ({len(lines)} matching lines)")
        for ln in lines[:4]:
            print(f"    {ln[:110]}")

print("\n=== AGENTS.md at the vault root: how big, and is it the 'constitution'? ===")
a = vault / "AGENTS.md"
if a.is_file():
    t = a.read_text(encoding="utf-8")
    heads = [ln.strip() for ln in t.splitlines() if ln.startswith("#")]
    print(f"  {len(t.splitlines())} lines, {len(t)} chars, {len(heads)} headings")
    for h in heads[:12]:
        print(f"    {h[:70]}")
else:
    print("  (absent)")

print("\n=== what commits into the vault on a schedule: Windows scheduled tasks ===")
ps = (
    "$t = Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { $_.TaskName -match 'vault|obsidian|archive|distill|kb|em[- ]|知识|归档|蒸馏|wiki|harvest' -or ($_.Actions | ForEach-Object { $_.Execute + ' ' + $_.Arguments }) -match 'vault|obsidian|archive|distill' };"
    "foreach ($x in $t) { $act = ($x.Actions | ForEach-Object { (Split-Path -Leaf $_.Execute) + ' ' + $_.Arguments }) -join ' ; '; '{0}  [{1}]  ->  {2}' -f $x.TaskName, $x.State, $act.Substring(0, [Math]::Min(120, $act.Length)) }"
)
r = subprocess.run(["pwsh", "-NoProfile", "-Command", ps], capture_output=True, text=True, encoding="utf-8", errors="replace")
print(r.stdout.strip() or "  (none matched, or the query failed)")
if r.stderr.strip():
    print("  stderr:", r.stderr.strip()[:200])

print("\n=== the distillation hook in this repo: where does it put the prefix? ===")
repo = Path(r"D:\DeskTop\WorkSpace\Code\embedded-project-manager")
hits = []
for p in sorted((repo / "EM-SKILL").rglob("*.py")):
    if "__pycache__" in p.parts:
        continue
    for i, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if re.search(r"""["']AI[:：]|f["']AI|AI: \{|"AI: |'AI: """, ln):
            hits.append((p.relative_to(repo).as_posix(), i, ln.strip()))
for h in hits:
    print(f"  {h[0]}:{h[1]}  {h[2][:100]}")
print(f"  ({len(hits)} places)")
