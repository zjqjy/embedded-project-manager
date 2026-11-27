"""
emstate.py 测试 — S23-E 前半部分验收
==================================

验收场景（任务书要求）：
1. 完整生命周期：分配步骤号 → 创建新步骤 → 推进状态 → 归档，每步后核对文件
2. 故意弄乱再体检：state.md 加到 60 行（报告）、删 status.json（修复）、索引加幽灵行（报告）
3. 全局登记：两个临时项目各跑一次，登记表两条、路径和时间都对

测试一律用临时目录，绝不碰本项目真实的 .em/，也绝不碰真实的 ~/.em（用 EM_HOME 指到临时目录）。
"""

import json
import sys
from pathlib import Path

import pytest

TOOLS_DIR = Path(__file__).resolve().parent.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import emstate  # noqa: E402


# ---------------------------------------------------------------------------
# 夹具：在临时目录里搭一个与本项目 .em/ 同构的最小状态目录
# ---------------------------------------------------------------------------

FEATURES_INDEX = """# features — 步骤索引总表

> v4 步骤索引。测试用。

| 步骤 | 名称 | 状态 | 目录 |
|------|------|------|------|
| S21 | distill-archive 对话知识自动蒸馏 | 🚧 开发中 | `S21-distill-archive/` |
| S23 | dual-core-architecture 双核重设计 | 🚧 开发中 | `S23-dual-core-architecture/` |

<!-- 尾注：表外文字应保持原样 -->
"""

STATE_MD = """# state.md — 项目当前状态

## Meta
- **项目**: test-project
- **类型**: general
- **当前步骤**: S23-dual-core-architecture 🚧
- **更新时间**: 2026-11-27

## 下一步动作
1. 开工 S23-D
2. 依据：features/S23-dual-core-architecture/plan.md

## 最近 3 条关键决策
- [2026-11-27] 检索以小节为单位（人写内容，程序不许动）
"""

STATUS_S23 = {
    "feature": "S23-dual-core-architecture",
    "grade": "deep",
    "stage": "in_progress",
    "substep": "S23-D",
    "updated": "2026-11-27",
}


@pytest.fixture()
def em(tmp_path: Path) -> Path:
    """最小 .em/ 结构：state.md + features/README.md + 两个步骤目录。"""
    state_dir = tmp_path / "proj" / ".em"
    (state_dir / "features" / "S21-distill-archive").mkdir(parents=True)
    (state_dir / "features" / "S23-dual-core-architecture").mkdir(parents=True)
    (state_dir / "state.md").write_text(STATE_MD, encoding="utf-8")
    (state_dir / "features" / "README.md").write_text(FEATURES_INDEX, encoding="utf-8")
    (state_dir / "features" / "S21-distill-archive" / "status.json").write_text(
        json.dumps({"feature": "S21-distill-archive", "stage": "in_progress"}, ensure_ascii=False),
        encoding="utf-8")
    (state_dir / "features" / "S23-dual-core-architecture" / "status.json").write_text(
        json.dumps(STATUS_S23, ensure_ascii=False), encoding="utf-8")
    return state_dir


def read(state_dir: Path, rel: str) -> str:
    return (state_dir / rel).read_text(encoding="utf-8")


def index_rows(state_dir: Path) -> list[list[str]]:
    rows = []
    for ln in read(state_dir, "features/README.md").splitlines():
        if ln.startswith("| S"):
            rows.append([c.strip() for c in ln.strip().strip("|").split("|")])
    return rows


# ---------------------------------------------------------------------------
# 1. 完整生命周期
# ---------------------------------------------------------------------------

def test_full_lifecycle(em):
    # --- 分配步骤号：最大 23 → 24，不允许复用 ---
    result = emstate.cmd_next(em)
    assert result == {"next": 24, "step": "S24"}

    # --- 创建新步骤 ---
    created = emstate.cmd_create(em, slug="em-state-tool", goal="EM 记账规则程序化", grade="std", number=None)
    assert created["created"] == "S24-em-state-tool"
    feat = em / "features" / "S24-em-state-tool"
    assert feat.is_dir()
    status = json.loads(read(em, "features/S24-em-state-tool/status.json"))
    assert status["feature"] == "S24-em-state-tool"
    assert status["stage"] == "planned"
    readme = read(em, "features/S24-em-state-tool/README.md")
    assert "# S24-em-state-tool — EM 记账规则程序化" in readme
    assert "中" in readme  # 档位写进状态卡（std → 中）
    # 索引加了一行
    rows = index_rows(em)
    assert ["S24", "EM 记账规则程序化", "📋 计划中", "`S24-em-state-tool/`"] in rows
    # state.md 更新了当前步骤和下一步动作，但人写的决策没动
    state = read(em, "state.md")
    assert "- **当前步骤**: S24-em-state-tool 🚧" in state
    assert "1. /em verify S24" in state
    assert "检索以小节为单位" in state  # 决策原文仍在

    # --- 推进状态 ---
    adv = emstate.cmd_advance(em, "S24", "verifying", note="待人工验证")
    assert adv["old_stage"] == "planned"
    assert adv["stage"] == "verifying"
    status = json.loads(read(em, "features/S24-em-state-tool/status.json"))
    assert status["stage"] == "verifying"
    readme = read(em, "features/S24-em-state-tool/README.md")
    assert "| 状态 | 🔄 验证中（待人工验证） |" in readme

    # --- 归档：整目录 mv 到 history/，索引去行 ---
    arch = emstate.cmd_archive(em, "S24")
    assert arch["archived"] == "S24-em-state-tool"
    assert not feat.exists()
    dest = em / "history" / "features" / "S24-em-state-tool"
    assert dest.is_dir()
    assert (dest / "plan.md").exists() is False  # 测试里没写 plan.md，目录整体搬即可
    assert (dest / "status.json").is_file()
    archived_status = json.loads(read(em, "history/features/S24-em-state-tool/status.json"))
    assert archived_status["stage"] == "archived"
    steps_in_index = [r[0] for r in index_rows(em)]
    assert "S24" not in steps_in_index
    assert "S21" in steps_in_index  # 其他行不受影响

    # --- 归档后步骤号不复用：下一个仍是 25 ---
    assert emstate.cmd_next(em) == {"next": 25, "step": "S25"}


def test_next_uses_status_json_even_without_dir(em):
    # 目录被误删但 status.json 里的 feature 名还在别的目录时，号不回退
    # （此处验证：只在目录名里找号；S23 存在 → 24）
    assert emstate.next_step_number(em) == 24


def test_create_rejects_bad_slug_and_existing_dir(em):
    with pytest.raises(ValueError):
        emstate.cmd_create(em, slug="bad slug!", goal="", grade="std", number=None)
    with pytest.raises(ValueError):
        emstate.cmd_create(em, slug="dual-core-architecture", goal="", grade="std", number=23)


def test_parse_step_ref_variants(em):
    assert emstate.parse_step_ref(em, "S23") == em / "features" / "S23-dual-core-architecture"
    assert emstate.parse_step_ref(em, "23") == em / "features" / "S23-dual-core-architecture"
    assert emstate.parse_step_ref(em, "S23-dual-core-architecture") == em / "features" / "S23-dual-core-architecture"
    with pytest.raises(ValueError):
        emstate.parse_step_ref(em, "S99")


def test_sync_index_rebuilds_from_status_json(em):
    # 把 S21 的 stage 改成 completed，索引状态应跟随；目录名没变
    s21 = em / "features" / "S21-distill-archive" / "status.json"
    s21.write_text(json.dumps({"feature": "S21-distill-archive", "stage": "completed", "title": "对话知识蒸馏"},
                              ensure_ascii=False), encoding="utf-8")
    result = emstate.sync_index(em)
    assert result["added_rows"] == [] and result["removed_rows"] == []
    rows = index_rows(em)
    assert ["S21", "对话知识蒸馏", "✅ 已完成", "`S21-distill-archive/`"] in rows
    assert ["S23", "dual-core-architecture 双核重设计", "🚧 开发中", "`S23-dual-core-architecture/`"] not in rows
    # S23 行按 status.json 重建（无 title → 用 slug）
    assert rows[-1][0] == "S23" and "dual-core-architecture" in rows[-1][1]
    # 表外文字保留
    assert "尾注" in read(em, "features/README.md")


# ---------------------------------------------------------------------------
# 2. 故意弄乱再体检
# ---------------------------------------------------------------------------

def test_doctor_mess_and_heal(em):
    # 弄乱 1：state.md 加到 60 行
    state = read(em, "state.md")
    padded = state + "".join(f"填充行 {i}\n" for i in range(60 - len(state.splitlines())))
    (em / "state.md").write_text(padded, encoding="utf-8")
    assert len(padded.splitlines()) >= 60
    # 弄乱 2：删掉一个 status.json
    (em / "features" / "S21-distill-archive" / "status.json").unlink()
    # 弄乱 3：索引里加一行不存在的步骤
    idx_file = em / "features" / "README.md"
    idx = read(em, "features/README.md").replace(
        "| S23 |", "| S99 | ghost 步骤 | 🚧 开发中 | `S99-ghost/` |\n| S23 |")
    idx_file.write_text(idx, encoding="utf-8")

    report = emstate.doctor(em, dry_run=False)

    # 修复 1：status.json 被补回（最小可用）
    assert any(f["check"] == "status.json 缺失" for f in report["fixes"])
    rebuilt = json.loads(read(em, "features/S21-distill-archive/status.json"))
    assert rebuilt["feature"] == "S21-distill-archive"
    assert rebuilt["stage"] == "unknown"
    # 报告 1：state.md 行数超标，修不了，必须报出来
    assert any(p["check"] == "state.md 行数预算" for p in report["problems"])
    assert len(read(em, "state.md").splitlines()) >= 60  # 程序没有替人删内容
    # 报告 2：幽灵索引行被报告；体检（保守起见）不删它，删由显式 sync-index
    assert any(p["check"] == "索引幽灵行" and "S99" in p["detail"] for p in report["problems"])
    assert "S99" in read(em, "features/README.md")
    assert not report["healthy"]

    # 显式 sync-index 清除幽灵行（以 status.json 为准）
    result = emstate.sync_index(em)
    assert result["removed_rows"] == ["S99"]
    assert "S99" not in read(em, "features/README.md")


def test_doctor_fixes_missing_index_row_and_stage_mismatch(em):
    # 索引里删掉 S21 那行，且 S23 的索引状态写成 completed 与 status.json 不符
    idx = read(em, "features/README.md").replace(
        "| S21 | distill-archive 对话知识自动蒸馏 | 🚧 开发中 | `S21-distill-archive/` |\n", ""
    ).replace("🚧 开发中 | `S23-", "✅ 已完成 | `S23-")
    (em / "features" / "README.md").write_text(idx, encoding="utf-8")

    report = emstate.doctor(em)
    checks = [f["check"] for f in report["fixes"]]
    assert "索引缺行" in checks and "索引状态不一致" in checks
    rows = index_rows(em)
    assert any(r[0] == "S21" and "开发中" in r[2] for r in rows)
    s23_row = next(r for r in rows if r[0] == "S23")
    assert "开发中" in s23_row[2]  # 按 status.json 修回
    assert report["healthy"]


def test_doctor_reports_duplicate_step_numbers(tmp_path):
    state_dir = tmp_path / "proj" / ".em"
    (state_dir / "features").mkdir(parents=True)
    (state_dir / "state.md").write_text("# t\n", encoding="utf-8")
    for name in ("S3-alpha", "S3-beta"):
        d = state_dir / "features" / name
        d.mkdir()
        (d / "status.json").write_text(json.dumps({"feature": name}), encoding="utf-8")
    report = emstate.doctor(state_dir)
    assert any(p["check"] == "步骤号重复" and "S3" in p["detail"] for p in report["problems"])


def test_doctor_dry_run_writes_nothing(em):
    (em / "features" / "S21-distill-archive" / "status.json").unlink()
    before = read(em, "features/README.md")
    report = emstate.doctor(em, dry_run=True)
    assert report["dry_run"] and report["fixes"]
    assert not (em / "features" / "S21-distill-archive" / "status.json").exists()
    assert read(em, "features/README.md") == before


# ---------------------------------------------------------------------------
# 3. 全局项目登记
# ---------------------------------------------------------------------------

def test_register_two_projects(tmp_path):
    home = tmp_path / "emhome"
    proj_a = tmp_path / "proj-a"
    proj_b = tmp_path / "proj-b"
    proj_a.mkdir()
    proj_b.mkdir()

    r1 = emstate.register_project(proj_a, home=home)
    r2 = emstate.register_project(proj_b, home=home)

    data = json.loads((home / "projects.json").read_text(encoding="utf-8"))
    paths = [p["path"] for p in data["projects"]]
    assert len(paths) == 2
    assert str(proj_a.resolve()) in paths
    assert str(proj_b.resolve()) in paths
    assert r1["last_active"] and r2["last_active"]
    # 重复登记同一项目只更新时间，不新增条目
    emstate.register_project(proj_a, home=home)
    data = json.loads((home / "projects.json").read_text(encoding="utf-8"))
    assert len(data["projects"]) == 2

    listing = emstate.list_projects(home=home)
    assert len(listing["projects"]) == 2
    by_path = {p["path"]: p for p in listing["projects"]}
    assert by_path[str(proj_a.resolve())]["name"] == "proj-a"
    assert by_path[str(proj_a.resolve())]["idle_days"] is not None
    assert by_path[str(proj_a.resolve())]["idle_days"] < 1  # 刚登记过


# ---------------------------------------------------------------------------
# 4. CLI 冒烟（--json 机器可读、人读文字、退出码）
# ---------------------------------------------------------------------------

def test_cli_next_and_doctor_json(em, tmp_path, capsys):
    em_home = ["--em-home", str(tmp_path / "emhome")]
    assert emstate.main(em_home + ["--state-dir", str(em), "--json", "next"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["next"] == 24

    (em / "features" / "S21-distill-archive" / "status.json").unlink()
    code = emstate.main(em_home + ["--state-dir", str(em), "--json", "doctor"])
    out = json.loads(capsys.readouterr().out)
    assert code == 0  # 只有可修问题 → 退出码 0
    assert any(f["check"] == "status.json 缺失" for f in out["fixes"])


def test_cli_human_output_and_projects(em, tmp_path, capsys, monkeypatch):
    em_home = ["--em-home", str(tmp_path / "emhome")]
    # 人读输出
    assert emstate.main(em_home + ["--state-dir", str(em), "next"]) == 0
    assert "S24" in capsys.readouterr().out

    # projects 子命令走 EM_HOME 环境变量（不碰真实 ~/.em）
    home = tmp_path / "emhome-cli"
    monkeypatch.setenv("EM_HOME", str(home))
    assert emstate.main(["--project-root", str(em.parent), "projects"]) == 0
    out = capsys.readouterr().out
    assert str(em.parent.resolve()) in out
    assert (home / "projects.json").is_file()


def test_cli_missing_state_dir(tmp_path, capsys):
    # --state-dir 指向不存在的目录 → 报错返回 1；--em-home 指向临时目录，绝不碰真实 ~/.em
    assert emstate.main(["--state-dir", str(tmp_path / "no-such"), "--em-home", str(tmp_path / "emhome"), "next"]) == 1
