# Why did the Codex check fail? Show the structural difference between backup and current, key names only.
import sys
import tomllib
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
HOME = Path.home()
bk = sorted((HOME / ".em" / "backups").glob("platform-configs_*"))[-1]
before = tomllib.loads((bk / "codex-original").read_text(encoding="utf-8-sig"))
now = tomllib.loads((HOME / ".codex" / "config.toml").read_text(encoding="utf-8-sig"))

print("top-level keys before:", sorted(before))
print("top-level keys now:   ", sorted(now))
print("added:", sorted(set(now) - set(before)), " removed:", sorted(set(before) - set(now)))
print("mcp_servers before:", "absent" if "mcp_servers" not in before else sorted(before["mcp_servers"]))
print("mcp_servers now:   ", sorted(now.get("mcp_servers", {})))


def shape(x, depth=0):
    if isinstance(x, dict):
        return {k: shape(v, depth + 1) for k, v in x.items()}
    if isinstance(x, list):
        return [shape(v, depth + 1) for v in x[:1]] + (["…"] if len(x) > 1 else [])
    return type(x).__name__


for k in sorted(set(before) | set(now)):
    b, n = before.get(k), now.get(k)
    if b != n:
        print(f"\n'{k}' differs:")
        print("  before:", shape(b))
        print("  now:   ", shape(n))
        if isinstance(b, dict) and isinstance(n, dict):
            for kk in sorted(set(b) | set(n)):
                if b.get(kk) != n.get(kk):
                    print(f"    -> key '{kk}': before {shape(b.get(kk))}  now {shape(n.get(kk))}")

# the raw text: did formatting survive?
raw_b = (bk / "codex-original").read_text(encoding="utf-8-sig")
raw_n = (HOME / ".codex" / "config.toml").read_text(encoding="utf-8-sig")
print("\nraw lines before/now:", len(raw_b.splitlines()), "/", len(raw_n.splitlines()))
print("every original line still present verbatim in the new file:", all(ln in raw_n.splitlines() for ln in raw_b.splitlines() if ln.strip()))
print("new lines that were not in the original:")
for ln in raw_n.splitlines():
    if ln.strip() and ln not in raw_b.splitlines():
        print("   ", ln if "key" not in ln.lower() and "token" not in ln.lower() else "    (a line mentioning key/token, value hidden)")
