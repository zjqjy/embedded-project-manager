"""
emstate.py 压缩（compact）测试 — S23-E 后半部分验收
=================================================

规则：state.md 超 50 行时程序自己压缩（只挪不删，挪进 journal.md）：
- Meta / 下一步动作 / 未完成待办（- [ ]）永不移动
- 决策只留最新 3 条、已完成待办（- [x]）与资料指针整表下沉 journal.md
- doctor 非 dry-run 自动压缩；dry-run 只报告（一个字节都不写）

测试一律用临时目录，绝不碰本项目真实的 .em/ 与 ~/.em（EM_HOME 指到临时目录）。
日期用 KB_TODAY 环境变量固定，时间固定 00:00。
"""

import hashlib
import sys
from pathlib import Path

import pytest

TOOLS_DIR = Path(__file__).resolve().parent.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import emstate  # noqa: E402

TODAY = "2026-11-27"
BUDGET = emstate.STATE_MD_LINE_BUDGET


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------------------
# 造数：与真实 .em/state.md 同构的超线 state.md（70 行）
# ---------------------------------------------------------------------------

def build_state_text() -> str:
    meta = [
        "## Meta",
        "- **项目**: test-project",
        "- **类型**: general",
        "- **当前步骤**: S23 🚧",
        "- **更新时间**: " + TODAY,
        "",
    ]
    next_act = [
        "## 下一步动作",
        "1. 开工 S23-D",
        "2. 依据：features/S23-dual-core-architecture/plan.md",
        "",
    ]
    # 8 条决策：日期从旧到新，最新 3 条是 11-06/07/08；每条 4 行（正文 + 3 行续行）
    decisions = ["## 最近 8 条关键决策"]
    for day in range(1, 9):
        decisions.append(f"- [2026-11-{day:02d}] 决策第 {day} 条：这是第 {day} 条关键决策的完整原文")
        decisions.append(f"  续行1：第 {day} 条的补充说明也必须逐字下沉")
        decisions.append(f"  续行2：第 {day} 条的背景交代同样逐字下沉")
        decisions.append(f"  续行3：第 {day} 条的影响范围也一字不落")
    decisions.append("")
    # 6 条待办：3 条已完成（挪走）、3 条未完成（不动）
    todos = ["## 阻塞项 / 待办"]
    for i in (1, 2, 3):
        todos.append(f"- [x] 已完成的待办 {i}：这条要下沉到 journal.md")
    todos.append("")
    for i in (1, 2, 3):
        todos.append(f"- [ ] 未完成的待办 {i}：这条一条都不能动")
    todos.append("")
    # 12 行的资料指针表
    pointers = ["## 详细资料指针", "| 内容 | 文件 |", "|------|------|"]
    for i in range(1, 11):
        pointers.append(f"| 资料 {i} | `docs/data-{i}.md` |")
    pointers.append("")
    lines = (
        ["# state.md — 测试项目", ""]
        + meta + next_act + decisions + todos + pointers
        + ["<!-- state.md 由 init/new/result/arch 命令自动维护；用户也可直接编辑 -->"]
    )
    assert len(lines) == 70, f"构造的 state.md 应为 70 行，实际 {len(lines)}"
    return "\n".join(lines) + "\n"


OLD_DECISIONS = [
    f"- [2026-11-{day:02d}] 决策第 {day} 条：这是第 {day} 条关键决策的完整原文"
    for day in range(1, 6)
]
DONE_TODOS = [f"- [x] 已完成的待办 {i}：这条要下沉到 journal.md" for i in (1, 2, 3)]
TABLE_LINES = ["| 内容 | 文件 |", "|------|------|"] + [
    f"| 资料 {i} | `docs/data-{i}.md` |" for i in range(1, 11)
]
UNCHECKED_TODOS = [f"- [ ] 未完成的待办 {i}：这条一条都不能动" for i in (1, 2, 3)]
JOURNAL_ORIGINAL = """# journal.md — 测试时间线

## [2026-11-20 10:00] 会话: 原有条目
- 原有内容必须逐字保留
"""


@pytest.fixture()
def em(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("KB_TODAY", TODAY)
    state_dir = tmp_path / "proj" / ".em"
    (state_dir / "features").mkdir(parents=True)
    (state_dir / "state.md").write_text(build_state_text(), encoding="utf-8")
    (state_dir / "journal.md").write_text(JOURNAL_ORIGINAL, encoding="utf-8")
    return state_dir


def read(state_dir: Path, rel: str) -> str:
    return (state_dir / rel).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. 70 行超线 state.md：压缩到预算内
# ---------------------------------------------------------------------------

def test_compact_over_budget_state_md(em):
    result = emstate.cmd_compact(em, dry_run=False)
    assert result["compacted"] and result["fits"]
    state = read(em, "state.md")
    lines = state.splitlines()
    assert len(lines) <= BUDGET
    assert f"state.md 70 行超线，压缩到 {result['lines_after']} 行" in result["message"]

    # Meta 与下一步动作逐字未变
    original = build_state_text().splitlines()
    assert original[2:8] == lines[2:8]
    assert original[8:12] == lines[8:12]

    # 决策只剩最新 3 条且顺序不变（11-06/07/08），标题改成「最近 3 条」
    assert "## 最近 3 条关键决策" in state
    for day in (6, 7, 8):
        assert f"[2026-11-{day:02d}] 决策第 {day} 条" in state
    for day in range(1, 6):
        assert f"[2026-11-{day:02d}] 决策第 {day} 条" not in state
    d6, d7, d8 = (state.index(f"[2026-11-{d:02d}] 决策第 {d} 条") for d in (6, 7, 8))
    assert d6 < d7 < d8

    # 未完成待办逐字在；已完成待办不在
    for ln in UNCHECKED_TODOS:
        assert ln in state
    for ln in DONE_TODOS:
        assert ln not in state

    # 资料指针整表不在了，只剩指向 journal 的一行
    assert emstate.POINTER_LINE in state
    for ln in TABLE_LINES:
        assert ln not in state

    # 尾注保留
    assert "<!-- state.md 由 init/new/result/arch 命令自动维护；用户也可直接编辑 -->" in state


def test_moved_content_lands_in_journal_verbatim(em):
    emstate.cmd_compact(em, dry_run=False)
    journal = read(em, "journal.md")
    # 原有内容逐字未变、新条目追加在末尾
    assert journal.startswith(JOURNAL_ORIGINAL)
    assert f"## [{TODAY} 00:00] 整理: state.md 超线，下沉了以下内容" in journal
    for ln in OLD_DECISIONS:
        assert ln in journal
    for day in range(1, 6):  # 决策的续行也逐字在
        assert f"  续行1：第 {day} 条的补充说明也必须逐字下沉" in journal
        assert f"  续行2：第 {day} 条的背景交代同样逐字下沉" in journal
    for ln in DONE_TODOS:
        assert ln in journal
    for ln in TABLE_LINES:
        assert ln in journal
    # 按来源分小标题
    assert "### 较早的决策" in journal
    assert "### 已完成的待办" in journal
    assert "### 资料指针" in journal


# ---------------------------------------------------------------------------
# 2. 没超线：什么都不做
# ---------------------------------------------------------------------------

def test_compact_noop_within_budget(em, tmp_path):
    (em / "state.md").write_text("# state.md\n\n## Meta\n- x\n", encoding="utf-8")
    before_state, before_journal = sha(em / "state.md"), sha(em / "journal.md")
    result = emstate.cmd_compact(em, dry_run=False)
    assert not result["compacted"]
    assert "不需要压缩" in result["message"]
    assert sha(em / "state.md") == before_state
    assert sha(em / "journal.md") == before_journal


# ---------------------------------------------------------------------------
# 3. dry-run：一个字节都不写，但报告说清楚
# ---------------------------------------------------------------------------

def test_compact_dry_run_writes_nothing(em):
    before_state, before_journal = sha(em / "state.md"), sha(em / "journal.md")
    result = emstate.cmd_compact(em, dry_run=True)
    assert result["compacted"] and result["fits"] and result["dry_run"]
    assert result["lines"] == 70 and result["lines_after"] <= BUDGET
    assert set(result["moved"]) == {"资料指针", "已完成的待办", "较早的决策"}
    assert sha(em / "state.md") == before_state
    assert sha(em / "journal.md") == before_journal


# ---------------------------------------------------------------------------
# 4. 压不下去：不能动的本身就超线
# ---------------------------------------------------------------------------

def test_compact_cannot_fit_reports_honestly(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("KB_TODAY", TODAY)
    state_dir = tmp_path / "proj2" / ".em"
    (state_dir / "features").mkdir(parents=True)
    lines = ["# state.md", "", "## Meta", "- **项目**: stuck", "", "## 下一步动作", "1. 没法再瘦了", "",
             "## 阻塞项 / 待办"]
    lines += [f"- [ ] 未完成待办 {i}" for i in range(50)]
    (state_dir / "state.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert len(lines) > BUDGET  # 不能动的本身就超线

    result = emstate.cmd_compact(state_dir, dry_run=False)
    assert not result["compacted"] and result["fits"] is False
    assert "没有任何可挪的内容" in result["message"] and "需要人来看" in result["message"]
    # 一条未完成待办都没动，Meta / 下一步动作没被动
    state = read(state_dir, "state.md")
    assert state == "\n".join(lines) + "\n"
    assert not (state_dir / "journal.md").exists()

    code = emstate.main(["--state-dir", str(state_dir), "--em-home", str(tmp_path / "emhome"), "compact"])
    assert code == 1


def test_compact_still_moves_what_it_can_when_it_cannot_reach_the_budget(tmp_path, monkeypatch):
    """压不到线也要把能挪的挪走：70 行压到 55 是实在的进步，不能因为没达标就一行不动。"""
    monkeypatch.setenv("KB_TODAY", TODAY)
    state_dir = tmp_path / "proj3" / ".em"
    (state_dir / "features").mkdir(parents=True)
    lines = ["# state.md", "", "## Meta", "- **项目**: big", "",
             "## 最近 3 条关键决策"]
    lines += [f"- [2026-10-{i:02d}] 旧决策 {i}" for i in range(1, 9)]           # 8 条，可砍到 3
    lines += ["", "## 阻塞项 / 待办"]
    lines += [f"- [x] 已完成 {i}" for i in range(6)]                             # 6 条可挪
    lines += [f"- [ ] 未完成 {i}" for i in range(44)]                            # 44 条不能动，光它们就压不进预算
    lines += ["", "## 下一步动作", "1. 继续"]
    before = "\n".join(lines) + "\n"
    (state_dir / "state.md").write_text(before, encoding="utf-8")
    before_lines = len(before.splitlines())
    assert before_lines > BUDGET

    result = emstate.cmd_compact(state_dir, dry_run=False)

    assert result["compacted"] is True, "有可挪的就得挪"
    assert result["fits"] is False, "未完成的待办本身就压不进预算"
    assert BUDGET < result["lines_after"] < before_lines
    after = read(state_dir, "state.md")
    for i in range(44):
        assert f"- [ ] 未完成 {i}" in after, "未完成的待办一条都不能动"
    assert "- [x] 已完成" not in after
    assert "- [2026-10-01] 旧决策" not in after and "- [2026-10-08] 旧决策" in after
    assert "## Meta" in after and "## 下一步动作" in after
    journal = read(state_dir, "journal.md")
    assert "下沉了以下内容" in journal and "- [x] 已完成 0" in journal and "- [2026-10-01] 旧决策" in journal
    assert "仍超预算" in result["message"]

    code = emstate.main(["--state-dir", str(state_dir), "--em-home", str(tmp_path / "emhome"), "compact"])
    assert code == 1, "没达标就要让 rec 知道该拒绝，退出码不能是 0"
    # doctor 走一遍：报告里说的是「压到了多少」，不是旧话「需人工瘦身」
    monkeypatch.setenv("PYTHONIOENCODING", "utf-8")
    state_dir2 = tmp_path / "proj4" / ".em"
    (state_dir2 / "features").mkdir(parents=True)
    (state_dir2 / "state.md").write_text(before, encoding="utf-8")
    report = emstate.doctor(state_dir2, dry_run=False)
    detail = " ".join(p["detail"] for p in report["problems"] if p["check"] == "state.md 行数预算")
    assert "能挪的都挪了" in detail and "需人工瘦身" not in detail
    assert not report["healthy"]


# ---------------------------------------------------------------------------
# 5. doctor 的自动压缩
# ---------------------------------------------------------------------------

def test_doctor_auto_compacts_and_reports_fix(em, tmp_path):
    report = emstate.doctor(em, dry_run=False)
    fix = next(f for f in report["fixes"] if f["check"] == "state.md 行数预算")
    assert "已压缩到" in fix["detail"] and "journal.md" in fix["detail"]
    assert len(read(em, "state.md").splitlines()) <= BUDGET
    # journal 里找得到下沉内容
    assert f"## [{TODAY} 00:00] 整理: state.md 超线" in read(em, "journal.md")


def test_doctor_dry_run_only_reports(em):
    before_state, before_journal = sha(em / "state.md"), sha(em / "journal.md")
    report = emstate.doctor(em, dry_run=True)
    problem = next(p for p in report["problems"] if p["check"] == "state.md 行数预算")
    assert "自动压缩" in problem["detail"] and "预计压到" in problem["detail"]
    assert sha(em / "state.md") == before_state  # 一个字节不变
    assert sha(em / "journal.md") == before_journal


# ---------------------------------------------------------------------------
# 6. 命令文档同步更新
# ---------------------------------------------------------------------------

COMMANDS_DIR = TOOLS_DIR.parent / "commands"


def test_rec_md_uses_auto_compaction():
    text = (COMMANDS_DIR / "rec.md").read_text(encoding="utf-8")
    assert "请先运行 /em migrate-state" not in text
    assert "压缩" in text


def test_migrate_state_md_explains_difference():
    text = (COMMANDS_DIR / "migrate-state.md").read_text(encoding="utf-8")
    assert "不是一回事" in text
    assert "自动压缩" in text


# ---------------------------------------------------------------------------
# 7. CLI 冒烟
# ---------------------------------------------------------------------------

def test_cli_compact_json(em, tmp_path, capsys):
    args = ["--state-dir", str(em), "--em-home", str(tmp_path / "emhome"), "--json", "compact"]
    assert emstate.main(args + ["--dry-run"]) == 0
    out = emstate.main(args)
    assert out == 0
