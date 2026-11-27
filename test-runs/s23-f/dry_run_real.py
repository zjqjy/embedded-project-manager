# Show what kb install would do on this machine, without installing anything and without writing a byte.
# Runs straight from the repo source. Reports paths and actions only; never prints file contents.
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
REPO = Path(r"D:\DeskTop\WorkSpace\Code\embedded-project-manager")
sys.path.insert(0, str(REPO / "kb" / "src"))
sys.path.insert(0, str(REPO / "kb" / "tests"))
from kb import cli, config  # noqa: E402

HOME = Path.home()


def home_state() -> dict:
    """Paths under the real home that an apply would create or change; hash the ones that exist."""
    import hashlib
    watched = [HOME / ".claude.json", HOME / ".claude" / "skills" / "kb", HOME / ".codex" / "config.toml",
               HOME / ".codex" / "skills" / "kb", HOME / ".gemini" / "settings.json", HOME / ".gemini" / "skills" / "kb",
               HOME / ".zcode" / "skills" / "kb", HOME / ".agents" / "skills" / "kb", HOME / ".kb"]
    out = {}
    for p in watched:
        if p.is_file():
            out[str(p)] = "file:" + hashlib.sha256(p.read_bytes()).hexdigest()[:12]
        elif p.is_dir():
            out[str(p)] = "dir"
        else:
            out[str(p)] = "absent"
    return out


before = home_state()
print("=== kb install (dry-run) against the real HOME, run from source, nothing installed ===\n")
code = cli.main(["install", "--pip", "user"])
print(f"\nexit code: {code}")
after = home_state()
changed = {k: (before[k], after[k]) for k in before if before[k] != after[k]}
print("\n=== did the dry-run change anything real? ===")
print("nothing changed" if not changed else "\n".join(f"  {k}: {a} -> {b}" for k, (a, b) in changed.items()))
sys.exit(0 if not changed else 1)
