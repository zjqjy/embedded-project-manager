# Read-only, second pass: correct call to infer_domain, and locate the scripts and the constitution the migration expects.
# Prints counts, directory and file names only; never a card title, body, or file content.
import json
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
REPO = Path(r"D:\DeskTop\WorkSpace\Code\embedded-project-manager")
sys.path.insert(0, str(REPO / "kb" / "src"))
from kb import migrate as m  # noqa: E402

vault = Path(json.loads((Path.home() / ".em" / "config.json").read_text(encoding="utf-8"))["vault_path"])

print("=== 1. what domain would each directory give (called with a string, as the migration does) ===")
dirs = sorted({p.parent.relative_to(vault).as_posix() for p in vault.rglob("*.md")
               if not any(part.startswith(".") for part in p.relative_to(vault).parts)})
for d in dirs:
    try:
        print(f"  {d:<34} -> {m.infer_domain(d)!r}")
    except Exception as exc:  # noqa: BLE001
        print(f"  {d:<34} -> error {type(exc).__name__}: {exc}")

print("\n=== 2. where are the scripts and the constitution the migration wants to retire? ===")
# what names does the migration look for?
for attr in ("RETIRED", "RETIRE", "LEGACY_SCRIPTS", "SCRIPTS_TO_RETIRE", "CONSTITUTION", "LEGACY_FILES", "OLD_RULES"):
    if hasattr(m, attr):
        v = getattr(m, attr)
        print(f"  migrate.{attr} = {v if not isinstance(v, dict) else sorted(v.keys())}")
import inspect  # noqa: E402
src = inspect.getsource(m)
names = sorted(set(re.findall(r'["\']([\w\-]+\.(?:py|ps1|sh|cmd|bat|md))["\']', src)))
print(f"  file names literally mentioned in migrate.py: {names}")

print("\n  any such files anywhere under the vault (hidden dirs included):")
wanted = set(names)
found = []
for p in vault.rglob("*"):
    if p.is_file() and (p.name in wanted or p.suffix.lower() in (".py", ".ps1", ".sh", ".cmd", ".bat")) and ".git" not in p.parts:
        found.append(p.relative_to(vault).as_posix())
for f in sorted(found)[:40]:
    print(f"    {f}")
print(f"  ({len(found)} found)")

print("\n=== 3. the 'AI:' commit prefix rule: which in-use files still state it? ===")
hits = []
for p in vault.rglob("*.md"):
    if ".git" in p.parts:
        continue
    t = p.read_text(encoding="utf-8", errors="replace")
    if re.search(r"AI:\s|提交信息.*AI|AI 前缀|commit.*前缀", t):
        hits.append(p.relative_to(vault).as_posix())
print(f"  files in the vault mentioning it: {len(hits)}")
for h in hits[:12]:
    print(f"    {h}")

print("\n=== 4. who is still committing with that prefix? recent subjects, prefix only ===")
r = subprocess.run(["git", "-C", str(vault), "log", "-40", "--format=%s"], capture_output=True, text=True, encoding="utf-8", errors="replace")
subjects = [s for s in r.stdout.splitlines() if s.strip()]
prefixed = [s for s in subjects if re.match(r"^(AI|em|EM)[:\-]\s", s) or s.startswith("[AI")]
print(f"  of the last {len(subjects)} commits, {len(prefixed)} carry an AI/tool prefix")
kinds = {}
for s in prefixed:
    k = re.match(r"^(\S+[:：]?)\s*(\S+)?", s)
    key = (k.group(1) if k else "?") + " " + (k.group(2) if k and k.group(2) else "")
    kinds[key] = kinds.get(key, 0) + 1
for k, n in sorted(kinds.items(), key=lambda e: -e[1])[:6]:
    print(f"    {n:>3}  {k[:40]}")

print("\n=== 5. hooks in the vault repo that might do the committing ===")
hooks = vault / ".git" / "hooks"
active = [p.name for p in hooks.iterdir() if p.is_file() and not p.name.endswith(".sample")] if hooks.is_dir() else []
print(f"  active git hooks: {active or '(none)'}")
cfg = subprocess.run(["git", "-C", str(vault), "config", "--get", "core.hooksPath"], capture_output=True, text=True).stdout.strip()
print(f"  core.hooksPath: {cfg or '(default)'}")
