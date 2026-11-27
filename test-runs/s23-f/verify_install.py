# After kb install --apply: prove each platform config changed ONLY by gaining the kb entry.
# Compares against my independent backup, not the installer's own .bak. Prints key names and counts, never values.
import json
import sys
import tomllib
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
HOME = Path.home()
bk = sorted((HOME / ".em" / "backups").glob("platform-configs_*"))[-1]
print(f"comparing against: {bk.name}\n")
ok = True


def check(cond, what):
    global ok
    ok &= bool(cond)
    print(f"  [{'通过' if cond else '没过'}] {what}")


def without(d, key):
    return {k: v for k, v in d.items() if k != key}


# ---- Claude: ~/.claude.json, a big file with 71 project records that must be untouched
now = json.loads((HOME / ".claude.json").read_text(encoding="utf-8-sig"))
before = json.loads((bk / "claude-original").read_text(encoding="utf-8-sig"))
print("Claude Code  ~/.claude.json")
check(set(now) == set(before), f"same top-level keys ({len(before)}); nothing added or removed")
check(without(now["mcpServers"], "kb") == before["mcpServers"], f"the {len(before['mcpServers'])} existing MCP servers are byte-for-byte the same objects")
check(now["mcpServers"].get("kb") == {"command": "kb-mcp", "args": []}, "kb entry is exactly command=kb-mcp")
check(now["projects"] == before["projects"], f"all {len(before['projects'])} project records untouched")
diff = [k for k in before if before[k] != now[k]]
check(diff == ["mcpServers"], f"only 'mcpServers' differs at top level (differing keys: {diff})")

# ---- Codex: ~/.codex/config.toml
print("\nCodex  ~/.codex/config.toml")
now_t = tomllib.loads((HOME / ".codex" / "config.toml").read_text(encoding="utf-8-sig"))
before_t = tomllib.loads((bk / "codex-original").read_text(encoding="utf-8-sig"))
# The original had no [mcp_servers] table at all, so gaining that one table is the expected change,
# not damage. Everything that existed before must be exactly as it was.
added = set(now_t) - set(before_t)
check(added <= {"mcp_servers"} and not (set(before_t) - set(now_t)), f"at most the 'mcp_servers' table was added (added: {sorted(added)}); nothing removed")
check(set(now_t.get("mcp_servers", {})) - {"kb"} == set(before_t.get("mcp_servers", {})), "existing MCP servers untouched")
check(now_t["mcp_servers"]["kb"].get("command") == "kb-mcp", "kb server is command=kb-mcp")
n2 = json.loads(json.dumps(now_t, default=str)); n2["mcp_servers"].pop("kb")
if not before_t.get("mcp_servers"):
    del n2["mcp_servers"]          # it did not exist before; an empty table must not be left behind
check(n2 == json.loads(json.dumps(before_t, default=str)), "everything that existed before is identical")
raw_b = (bk / "codex-original").read_text(encoding="utf-8-sig").splitlines()
raw_n = (HOME / ".codex" / "config.toml").read_text(encoding="utf-8-sig").splitlines()
check(all(ln in raw_n for ln in raw_b if ln.strip()), f"all {len([l for l in raw_b if l.strip()])} original lines still present verbatim")

# ---- Gemini: ~/.gemini/settings.json
print("\nGemini  ~/.gemini/settings.json")
now_g = json.loads((HOME / ".gemini" / "settings.json").read_text(encoding="utf-8-sig"))
before_g = json.loads((bk / "gemini-original").read_text(encoding="utf-8-sig"))
check(set(now_g) == set(before_g), f"same top-level keys ({sorted(before_g)})")
check(now_g["mcpServers"].get("kb") == {"command": "kb-mcp", "args": []}, "kb entry is exactly command=kb-mcp")
g2 = json.loads(json.dumps(now_g)); g2["mcpServers"].pop("kb")
check(g2 == before_g, "everything else is identical")

# ---- thin skill files
print("\nthin SKILL.md per platform")
for root in (".claude", ".zcode", ".codex", ".gemini"):
    p = HOME / root / "skills" / "kb" / "SKILL.md"
    text = p.read_text(encoding="utf-8") if p.is_file() else ""
    check(p.is_file() and "kb search" in text and "kb read" in text and "kb propose" in text, f"{root}/skills/kb/SKILL.md present and names the commands")

# ---- ZCode config deliberately not written
print("\nZCode MCP config: not written (no verified format) — still a manual step")

print("\nRESULT:", "all checks passed" if ok else "SOMETHING IS WRONG")
sys.exit(0 if ok else 1)
