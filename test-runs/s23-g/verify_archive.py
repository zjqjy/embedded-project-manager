# Independent check of the one irreversible path in kb migrate: archiving .emv2/.
# I wrote this myself rather than trusting the subagent's test. Fake project in TEMP, real code.
import datetime as dt
import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
REPO = Path(r"D:\DeskTop\WorkSpace\Code\embedded-project-manager")
sys.path.insert(0, str(REPO / "kb" / "src"))
from kb import migrate as m  # noqa: E402

os.environ["KB_TODAY"] = "2026-11-27"
sandbox = Path(tempfile.mkdtemp(prefix="kb-g-verify-"))
results = []


def make_project(name: str) -> Path:
    proj = sandbox / name
    (proj / ".emv2" / "sub" / "deep").mkdir(parents=True)
    (proj / ".emv2" / "state.md").write_text("# old state\nkeep me\n", encoding="utf-8")
    (proj / ".emv2" / "sub" / "a.json").write_text('{"x": 1}', encoding="utf-8")
    (proj / ".emv2" / "sub" / "deep" / "notes.md").write_text("中文内容，逐字节核对\n", encoding="utf-8")
    (proj / ".emv2" / "empty.bin").write_bytes(bytes(range(256)))  # binary, so an encoding slip would show
    (proj / ".em" / "features").mkdir(parents=True)
    return proj


def snapshot(root: Path) -> dict:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}


def record(ok: bool, what: str) -> None:
    results.append(ok)
    print(f"  [{'通过' if ok else '没过'}] {what}")


# ---- 1. dry-run must not touch a byte
proj = make_project("dry")
before = snapshot(proj)
try:
    report = m.archive_emv2(proj, proj / ".em" / "history", apply=False)
    failed = None
except Exception as exc:  # noqa: BLE001
    report, failed = None, exc
record(failed is None, f"dry-run returns without raising ({type(failed).__name__ if failed else 'ok'})")
record(snapshot(proj) == before, "dry-run: every file in the project is byte-identical afterwards")
record((proj / ".emv2").is_dir(), "dry-run: .emv2/ still there")

# ---- 2. apply, success path: copy must be exact, original gone
proj = make_project("ok")
before = snapshot(proj / ".emv2")
m.archive_emv2(proj, proj / ".em" / "history", apply=True)
copies = list((proj / ".em" / "history").glob("emv2-*"))
record(len(copies) == 1, f"apply: exactly one archive directory created ({[c.name for c in copies]})")
if copies:
    after = snapshot(copies[0])
    record(after == before, f"apply: archive is a byte-exact copy ({len(before)} files, hashes equal)")
    record(not (proj / ".emv2").exists(), "apply: original .emv2/ removed after the copy was verified")

# ---- 3. apply, backup cannot be created: original must survive, no half-made archive
proj = make_project("fail")
blocker = proj / ".em" / "history"          # a plain FILE where the archive directory is needed
blocker.write_text("in the way", encoding="utf-8")
before = snapshot(proj / ".emv2")
try:
    m.archive_emv2(proj, blocker, apply=True)
    raised = "nothing"
except Exception as exc:  # noqa: BLE001
    raised = type(exc).__name__
record(raised != "nothing", f"apply with the backup path blocked: raises instead of continuing ({raised})")
record((proj / ".emv2").is_dir() and snapshot(proj / ".emv2") == before, "blocked backup: original .emv2/ intact, byte for byte")
leftovers = [p for p in (sandbox / "fail").rglob("emv2-*")]
record(not leftovers, f"blocked backup: no half-finished archive left behind ({leftovers or 'none'})")
record(blocker.read_text(encoding="utf-8") == "in the way", "blocked backup: the file that was in the way is untouched")

# ---- 4. running apply twice on the same project does not blow up or duplicate
proj = make_project("twice")
m.archive_emv2(proj, proj / ".em" / "history", apply=True)
try:
    second = m.archive_emv2(proj, proj / ".em" / "history", apply=True)
    note = "returned normally"
except Exception as exc:  # noqa: BLE001
    note = f"raised {type(exc).__name__}: {exc}"
archives = list((proj / ".em" / "history").glob("emv2-*"))
record(len(archives) == 1, f"second apply on an already-migrated project: {note}; archive count stays 1 ({len(archives)})")

os.chdir(tempfile.gettempdir())
for p in sandbox.rglob("*"):
    try:
        os.chmod(p, 0o666)
    except OSError:
        pass
try:
    os.chmod(sandbox, 0o777)
except OSError:
    pass
shutil.rmtree(sandbox, ignore_errors=True)
print(f"\n{sum(results)}/{len(results)} passed; sandbox removed: {not sandbox.exists()}")
sys.exit(0 if all(results) else 1)
