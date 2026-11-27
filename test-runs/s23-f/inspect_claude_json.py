# Look at ~/.claude.json as a structure only: size, top-level keys, entry counts. Never print values.
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
p = Path.home() / ".claude.json"
print(f"exists: {p.is_file()}  size: {p.stat().st_size if p.is_file() else 0} bytes")
raw = p.read_text(encoding="utf-8")
data = json.loads(raw)
print(f"top-level keys ({len(data)}): {sorted(data.keys())}")
for k in sorted(data):
    v = data[k]
    if isinstance(v, dict):
        print(f"  {k}: dict with {len(v)} entries")
    elif isinstance(v, list):
        print(f"  {k}: list of {len(v)}")
    else:
        print(f"  {k}: {type(v).__name__}")
servers = data.get("mcpServers") or {}
print(f"mcpServers: {sorted(servers.keys()) if servers else '(none yet)'}")
print(f"a 'kb' entry already present: {'kb' in servers}")
lines = raw.count("\n")
print(f"formatting: {lines} lines in the file; {raw.count(': ')} occurrences of ': ' (pretty-printed would have many)")
print(f"starts with a BOM: {raw.startswith(chr(0xfeff))}")
print(f"file ends with a newline: {raw.endswith(chr(10))}")
# what a round trip through the installer's writer would do to the size
reserialized = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
print(f"after the installer rewrites it (json.dumps indent=2): {len(reserialized.encode('utf-8'))} bytes, {reserialized.count(chr(10)) + 1} lines")
