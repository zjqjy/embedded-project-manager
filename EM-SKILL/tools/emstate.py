"""
EM-SKILL emstate — EM 记账规则程序化（S23-E 前半部分）
=====================================================

把原本靠 AI 自觉执行的记账规则变成程序强制执行：
步骤号分配、步骤创建、状态推进、归档、索引同步、体检自愈、全局项目登记。

规则依据：
- docs/LIFECYCLE.md（v4：features/S<N>-<slug>/ 一目录一步骤，归档 = 整目录 mv 到 history/）
- commands/new.md（步骤编号 S<数字>，废弃不复用）
- .em/features/README.md（步骤索引总表，以 features/*/status.json 为准重建）

CLI（每个子命令均可独立运行，--json 输出机器可读）：
    python emstate.py next                          # 分配下一个步骤号（最大号+1，不复用）
    python emstate.py create --slug my-feature --goal "一句话目标" [--grade std] [--number N]
    python emstate.py advance S24 --stage in_progress [--note "备注"]
    python emstate.py archive S24                   # 整目录移到 history/features/
    python emstate.py sync-index                    # 以 features/*/status.json 重建索引表
    python emstate.py doctor [--dry-run]            # 体检 + 自愈（程序管的字段才修）
    python emstate.py compact [--dry-run]           # state.md 超线时自动压缩（挪进 journal.md，只挪不删）
    python emstate.py projects                      # 列出所有登记过的项目和多久没动

全局登记：任何项目跑过本程序都会登记到 ~/.em/projects.json
（可用环境变量 EM_HOME 覆盖用户目录，便于测试与多环境）。

体检自愈边界（plan.md S23）：
- 程序管的字段（status.json 缺失、索引缺行/状态不一致）→ 直接修并报告
- 人写的内容（决策、计划正文）→ 一律不动
- 修不了的（压缩后 state.md 仍超 50 行）→ 只报告
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from datetime import datetime, date
from pathlib import Path
from typing import Any

STATE_DIR_NAMES = (".em", ".emv2")
STATE_MD_LINE_BUDGET = 50
PROJECTS_FILENAME = "projects.json"

STAGE_LABELS = {
    "planned": "📋 计划中",
    "in_progress": "🚧 开发中",
    "verifying": "🔄 验证中",
    "completed": "✅ 已完成",
    "archived": "📦 已归档",
    "unknown": "❓ 未知",
}

INDEX_TABLE_HEADER = "| 步骤 | 名称 | 状态 | 目录 |"
INDEX_ROW_RE = re.compile(r"^\|\s*S(\d+)\S*\s*\|")
STEP_DIR_RE = re.compile(r"^S(\d+)-(.+)$")


# ---------------------------------------------------------------------------
# 基础定位
# ---------------------------------------------------------------------------

def find_state_dir(start: Path) -> Path | None:
    """从 start 向上找 `.em/`（优先）或 `.emv2/`（旧版回退）。"""
    current = start.resolve()
    for p in [current] + list(current.parents):
        for d in STATE_DIR_NAMES:
            candidate = p / d
            if candidate.is_dir():
                return candidate
    return None


def today() -> str:
    env = os.environ.get("KB_TODAY")
    if env:
        try:
            date.fromisoformat(env)
            return env
        except ValueError:
            pass  # 格式不对就当没设，退回当天
    return date.today().isoformat()


def em_home() -> Path:
    """用户级 EM 目录：EM_HOME 环境变量优先，否则 ~/.em。"""
    env = os.environ.get("EM_HOME")
    return Path(env).expanduser() if env else Path.home() / ".em"


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _atomic_write(path: Path, text: str) -> None:
    """先写 .tmp 再 rename，不留半成品。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    _write_text(tmp, text)
    os.replace(tmp, path)


def _load_json(path: Path) -> Any:
    return json.loads(_read_text(path))


# ---------------------------------------------------------------------------
# 步骤目录扫描
# ---------------------------------------------------------------------------

def list_feature_dirs(state_dir: Path) -> list[Path]:
    features = state_dir / "features"
    if not features.is_dir():
        return []
    return sorted(
        (d for d in features.iterdir() if d.is_dir() and STEP_DIR_RE.match(d.name)),
        key=lambda d: int(STEP_DIR_RE.match(d.name).group(1)),  # type: ignore[union-attr]
    )


def parse_step_ref(state_dir: Path, ref: str) -> Path:
    """把 `S24` / `24` / `S24-slug` 解析成实际存在的步骤目录；找不到则抛 ValueError。"""
    m = re.match(r"^S?(\d+)", ref.strip())
    if not m:
        raise ValueError(f"无法识别步骤编号: {ref!r}（期望形如 S24 / 24 / S24-slug）")
    num = int(m.group(1))
    for d in list_feature_dirs(state_dir):
        if int(STEP_DIR_RE.match(d.name).group(1)) == num:  # type: ignore[union-attr]
            return d
    raise ValueError(f"找不到步骤 S{num} 对应的目录")


def load_status(feature_dir: Path) -> dict:
    status_file = feature_dir / "status.json"
    if status_file.is_file():
        data = _load_json(status_file)
        if isinstance(data, dict):
            return data
    return {}


def write_status(feature_dir: Path, status: dict) -> None:
    status.setdefault("feature", feature_dir.name)
    _write_text(feature_dir / "status.json", json.dumps(status, ensure_ascii=False, indent=2) + "\n")


def stage_label(stage: str) -> str:
    return STAGE_LABELS.get(stage, stage or STAGE_LABELS["unknown"])


# stage → 索引状态格里应出现的关键词（用于宽松比对，避免覆盖人写的备注）
STAGE_KEYWORDS = {
    "planned": "计划",
    "in_progress": "开发",
    "verifying": "验证",
    "completed": "完成",
    "archived": "归档",
}


def _annotation_of(status_cell: str) -> str:
    """提取人写的括号备注，如「🚧 开发中（待验收）」→「（待验收）」。"""
    m = re.search(r"（[^）]*）", status_cell)
    return m.group(0) if m else ""


def status_cell_matches(status_cell: str, stage: str) -> bool:
    """索引状态格与 status.json 的 stage 是否一致（宽松：关键词出现即算一致）。"""
    keyword = STAGE_KEYWORDS.get(stage)
    return bool(keyword and keyword in status_cell)


def merged_status_cell(status_cell: str, stage: str) -> str:
    """重写状态格：程序只动 emoji+标签，人写的括号备注原样保留。"""
    return stage_label(stage) + _annotation_of(status_cell)


def next_step_number(state_dir: Path) -> int:
    """步骤号 = 现有最大号 + 1（features/ 与 history/features/ 都算），废弃不复用。"""
    numbers: set[int] = set()
    dirs = list_feature_dirs(state_dir)
    history = state_dir / "history" / "features"
    if history.is_dir():
        dirs += [d for d in history.iterdir() if d.is_dir() and STEP_DIR_RE.match(d.name)]
    for d in dirs:
        numbers.add(int(STEP_DIR_RE.match(d.name).group(1)))  # type: ignore[union-attr]
        status = load_status(d)
        fm = re.match(r"^S(\d+)", str(status.get("feature", "")))
        if fm:
            numbers.add(int(fm.group(1)))
    return (max(numbers) + 1) if numbers else 1


# ---------------------------------------------------------------------------
# 索引表（features/README.md）
# ---------------------------------------------------------------------------

def parse_index(state_dir: Path) -> dict:
    """解析 features/README.md，返回 {before, header, rows, after}。

    rows: [{step, name, status, dir, raw}]；raw 为原始行，未改动的行保持原样。
    """
    index_file = state_dir / "features" / "README.md"
    text = _read_text(index_file) if index_file.is_file() else ""
    lines = text.splitlines()
    header_idx = next((i for i, ln in enumerate(lines) if "步骤" in ln and "|" in ln), None)
    if header_idx is None:
        return {"before": lines, "header": None, "rows": [], "after": []}
    rows: list[dict] = []
    i = header_idx + 2  # 跳过分隔行 |---|
    while i < len(lines) and lines[i].lstrip().startswith("|"):
        raw = lines[i]
        m = INDEX_ROW_RE.match(raw.strip())
        if m:
            cells = [c.strip() for c in raw.strip().strip("|").split("|")]
            while len(cells) < 4:
                cells.append("")
            rows.append({
                "step": f"S{m.group(1)}",
                "name": cells[1],
                "status": cells[2],
                "dir": cells[3].strip("`"),
                "raw": raw,
            })
        i += 1
    return {
        "before": lines[:header_idx],
        "header": [lines[header_idx], lines[header_idx + 1] if header_idx + 1 < len(lines) else "|---|---|---|---|"],
        "rows": rows,
        "after": lines[i:],
    }


def render_index(parsed: dict) -> str:
    header = parsed["header"] or [INDEX_TABLE_HEADER, "|------|------|------|------|"]
    out = parsed["before"] + header
    for row in parsed["rows"]:
        if row.get("raw") is not None and not row.pop("_changed", False):
            out.append(row["raw"])  # 未改动的行保持原样（含人写的备注）
        else:
            out.append(f"| {row['step']} | {row['name']} | {row['status']} | `{row['dir']}` |")
    out += parsed["after"]
    return "\n".join(out).rstrip("\n") + "\n"


def _mark_changed(row: dict) -> None:
    row["_changed"] = True
    row["raw"] = None


def build_row_from_status(feature_dir: Path, old_status_cell: str = "") -> dict:
    status = load_status(feature_dir)
    stage = str(status.get("stage", "unknown"))
    cell = merged_status_cell(old_status_cell, stage) if old_status_cell else stage_label(stage)
    slug = feature_dir.name.split("-", 1)[1] if "-" in feature_dir.name else feature_dir.name
    name = str(status.get("title") or slug)
    return {
        "step": feature_dir.name.split("-", 1)[0],
        "name": name,
        "status": cell,
        "dir": f"{feature_dir.name}/",
        "raw": None,
    }


def sync_index(state_dir: Path) -> dict:
    """以 features/*/status.json 为准重建索引表（只动表，表外的说明文字不动）。"""
    parsed = parse_index(state_dir)
    existing = {r["step"]: r for r in parsed["rows"]}
    result: dict = {"removed_rows": [], "kept_rows": [], "added_rows": []}
    new_rows: list[dict] = []
    dirs_by_step = {f"S{STEP_DIR_RE.match(d.name).group(1)}": d for d in list_feature_dirs(state_dir)}  # type: ignore[union-attr]
    for step, row in existing.items():
        if step in dirs_by_step:
            fresh = build_row_from_status(dirs_by_step[step], row["status"])
            fresh["raw"] = row["raw"] if (fresh["name"] == row["name"] and fresh["status"] == row["status"]) else None
            new_rows.append(fresh)
            result["kept_rows"].append(step)
        else:
            result["removed_rows"].append(step)
    for step, d in dirs_by_step.items():
        if step not in existing:
            new_rows.append(build_row_from_status(d))
            result["added_rows"].append(step)
    new_rows.sort(key=lambda r: int(r["step"][1:]))
    parsed["rows"] = new_rows
    _write_text(state_dir / "features" / "README.md", render_index(parsed))
    return result


# ---------------------------------------------------------------------------
# state.md（只动程序管的两个字段：当前步骤 / 下一步动作第 1 条）
# ---------------------------------------------------------------------------

def update_state_md(state_dir: Path, current_step: str, next_action: str) -> dict:
    """更新 state.md 的「当前步骤」与「下一步动作」第 1 条；其余内容一律不动。"""
    state_file = state_dir / "state.md"
    if not state_file.is_file():
        return {"updated": False, "reason": "state.md 不存在"}
    lines = _read_text(state_file).splitlines()
    changed = []
    for i, ln in enumerate(lines):
        if re.match(r"^- \*\*当前步骤\*\*:", ln):
            lines[i] = f"- **当前步骤**: {current_step}"
            changed.append("当前步骤")
            break
    in_next = False
    for i, ln in enumerate(lines):
        if ln.strip().startswith("##"):
            in_next = "下一步动作" in ln
            continue
        if in_next and re.match(r"^\d+\.\s", ln):
            lines[i] = f"1. {next_action}"
            changed.append("下一步动作")
            break
    if not changed:
        return {"updated": False, "reason": "未找到可更新的字段（当前步骤 / 下一步动作）"}
    _write_text(state_file, "\n".join(lines).rstrip("\n") + "\n")
    return {"updated": True, "fields": changed}


# ---------------------------------------------------------------------------
# 子命令：next / create / advance / archive / sync-index / doctor / projects
# ---------------------------------------------------------------------------

def cmd_next(state_dir: Path) -> dict:
    n = next_step_number(state_dir)
    return {"next": n, "step": f"S{n}"}


GRADE_LABELS = {"light": "轻", "std": "中", "deep": "重"}


def _render_feature_readme(feature: str, goal: str, grade: str, status: str) -> str:
    return f"""# {feature} — {goal}

> 状态卡：feature 目录的入口，`/em pi` 与 `/em stat -v` 扫描本行

| 字段 | 值 |
|------|-----|
| 状态 | {status} |
| 档位 | {GRADE_LABELS.get(grade, grade)} |
| 日期 | {today()} |
| HVR | `hvr.md`（verify 后存在） |

## 一句话目标
{goal}
"""


def cmd_create(state_dir: Path, slug: str, goal: str, grade: str, number: int | None) -> dict:
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_-]*$", slug):
        raise ValueError(f"slug 只允许字母/数字/-/_，收到: {slug!r}")
    n = number if number is not None else next_step_number(state_dir)
    feature = f"S{n}-{slug}"
    feature_dir = state_dir / "features" / feature
    if feature_dir.exists():
        raise ValueError(f"目录已存在: {feature_dir}")
    stage = "planned"
    status_text = stage_label(stage) + (f"（{goal}）" if goal else "")
    feature_dir.mkdir(parents=True)
    write_status(feature_dir, {
        "feature": feature,
        "grade": grade,
        "stage": stage,
        "title": goal or slug,
        "updated": today(),
    })
    _write_text(feature_dir / "README.md", _render_feature_readme(feature, goal or slug, grade, status_text))

    # 索引加一行
    parsed = parse_index(state_dir)
    if parsed["header"] is not None:
        parsed["rows"].append(build_row_from_status(feature_dir))
        _write_text(state_dir / "features" / "README.md", render_index(parsed))

    # state.md 更新当前步骤与下一步动作（new.md 收尾：下一步 = /em verify s<N>）
    state_result = update_state_md(
        state_dir,
        current_step=f"{feature} 🚧",
        next_action=f"/em verify S{n}",
    )
    return {
        "created": feature,
        "dir": str(feature_dir),
        "status_json": str(feature_dir / "status.json"),
        "readme": str(feature_dir / "README.md"),
        "index_updated": parsed["header"] is not None,
        "state_md": state_result,
    }


def _set_readme_status(feature_dir: Path, status_text: str) -> bool:
    readme = feature_dir / "README.md"
    if not readme.is_file():
        return False
    lines = _read_text(readme).splitlines()
    for i, ln in enumerate(lines):
        if re.match(r"^\|\s*状态\s*\|", ln):
            lines[i] = f"| 状态 | {status_text} |"
            _write_text(readme, "\n".join(lines).rstrip("\n") + "\n")
            return True
    return False


def cmd_advance(state_dir: Path, ref: str, stage: str, note: str | None) -> dict:
    feature_dir = parse_step_ref(state_dir, ref)
    status = load_status(feature_dir)
    old_stage = str(status.get("stage", "unknown"))
    status["stage"] = stage
    status["updated"] = today()
    write_status(feature_dir, status)
    status_text = stage_label(stage) + (f"（{note}）" if note else "")
    readme_ok = _set_readme_status(feature_dir, status_text)
    return {
        "feature": feature_dir.name,
        "old_stage": old_stage,
        "stage": stage,
        "readme_updated": readme_ok,
        "updated": status["updated"],
    }


def cmd_archive(state_dir: Path, ref: str) -> dict:
    feature_dir = parse_step_ref(state_dir, ref)
    history_dir = state_dir / "history" / "features"
    dest = history_dir / feature_dir.name
    if dest.exists():
        raise ValueError(f"归档目标已存在，拒绝覆盖: {dest}")
    history_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(feature_dir), str(dest))

    # 索引去掉这一行（其余行保持原样）
    parsed = parse_index(state_dir)
    step_label = feature_dir.name.split("-", 1)[0]
    parsed["rows"] = [r for r in parsed["rows"] if r["step"] != step_label]
    _write_text(state_dir / "features" / "README.md", render_index(parsed))

    status = load_status(dest)
    status["stage"] = "archived"
    status["archived"] = today()
    write_status(dest, status)
    return {
        "archived": feature_dir.name,
        "dest": str(dest),
        "index_row_removed": step_label,
    }


# ---------------------------------------------------------------------------
# state.md 压缩（compact）—— 只挪不删，被挪走的每一个字都进 journal.md
# ---------------------------------------------------------------------------

DATE_IN_ITEM_RE = re.compile(r"^- \[(\d{4}-\d{2}-\d{2})\]")
CHECKED_TODO_RE = re.compile(r"^- \[x\]\s", re.IGNORECASE)
POINTER_LINE = "见 journal.md 的「资料指针」一节"


def _split_sections(text: str) -> tuple[list[str], list[tuple[str, list[str]]]]:
    """按 `## ` 切小节。返回 (首节前的行, [(标题行, 正文行)])。"""
    lines = text.splitlines()
    first = next((i for i, ln in enumerate(lines) if ln.startswith("## ")), len(lines))
    head = lines[:first]
    sections: list[tuple[str, list[str]]] = []
    i = first
    while i < len(lines):
        header = lines[i]
        j = next((k for k in range(i + 1, len(lines)) if lines[k].startswith("## ")), len(lines))
        sections.append((header, lines[i + 1:j]))
        i = j
    return head, sections


def _section_index(sections: list[tuple[str, list[str]]], *keywords: str) -> int | None:
    """按关键词找小节（标题里所有关键词都出现才算），找不到返回 None。"""
    for idx, (header, _body) in enumerate(sections):
        if all(kw in header for kw in keywords):
            return idx
    return None


def _decisions_split(body: list[str]) -> tuple[list[int], list[tuple[str | None, list[str]]]]:
    """把决策小节正文切成逐条列表项。返回 (非列表行的下标, [(日期或 None, 原始行)])。"""
    items: list[tuple[str | None, list[str]]] = []
    non_item: list[int] = []
    current: list[str] | None = None
    current_date: str | None = None
    for i, ln in enumerate(body):
        if ln.startswith("- "):
            m = DATE_IN_ITEM_RE.match(ln)
            current = [ln]
            current_date = m.group(1) if m else None
            items.append((current_date, current))
        elif ln.strip() and current is not None:
            current.append(ln)  # 列表项的续行归上一条
        elif ln.strip():
            non_item.append(i)
    return non_item, items


def _compact_decisions(header: str, body: list[str]) -> tuple[str, list[str], list[str]]:
    """决策只留最新 3 条。返回 (新标题, 新正文, 被挪走的原始行)。"""
    non_item, items = _decisions_split(body)
    # 新旧排序：有日期的按日期降序在前，没有日期的视为更旧排在后面；输出仍按原顺序
    order = {id(it): i for i, it in enumerate(items)}
    ranked = sorted(items, key=lambda it: it[0] or "", reverse=True)
    keep = sorted(ranked[:3], key=lambda it: order[id(it)])
    drop = sorted(ranked[3:], key=lambda it: order[id(it)])
    kept_lines = [ln for _, lines in keep for ln in lines]
    moved = [ln for _, lines in drop for ln in lines]
    if not drop:
        return header, body, []
    new_header = re.sub(r"最近\s*\d+\s*条", "最近 3 条", header)
    new_body = [body[i] for i in non_item] + kept_lines + _trailing_blanks(body)
    return new_header, new_body, moved


def _trailing_blanks(body: list[str]) -> list[str]:
    """小节正文末尾的空行（渲染时当小节间分隔，保持原排版）。"""
    out: list[str] = []
    for ln in reversed(body):
        if ln.strip():
            break
        out.append(ln)
    return list(reversed(out))


def compact_state_text(text: str, budget: int) -> tuple[str, dict]:
    """分阶段压缩 state.md 文本，直到不超预算或无可挪内容。

    返回 (压缩后的文本, 挪走的内容)；没超预算返回 (原文, 空)。
    挪完仍超线也返回挪过的结果，挪空的字典表示没有任何可挪的。
    阶段顺序：资料指针（整表）→ 已完成待办 → 决策砍到 3 条。Meta / 下一步动作 / 未完成待办一律不动。
    """
    if len(text.splitlines()) <= budget:
        return text, {}

    head, sections = _split_sections(text)
    moved: dict[str, list[str]] = {}

    def render() -> str:
        out = list(head)
        for header, body in sections:
            out.append(header)
            out.extend(body)
        return "\n".join(out).rstrip("\n") + "\n"

    def over() -> bool:
        return len(render().splitlines()) > budget

    # 阶段 1：详细资料指针整表下沉（尾注 HTML 注释留在 state.md）
    idx = _section_index(sections, "资料", "指针")
    if idx is not None:
        header, body = sections[idx]
        table_lines = [ln for ln in body if ln.strip() and not ln.strip().startswith("<!--")]
        tail_notes = [ln for ln in body if ln.strip() and ln.strip().startswith("<!--")]
        if table_lines:
            moved["资料指针"] = table_lines
            sections[idx] = (header, [POINTER_LINE] + tail_notes + _trailing_blanks(body))
            if not over():
                return render(), moved

    # 阶段 2：已完成的待办（- [x]）下沉；未完成的 - [ ] 一条不动
    idx = _section_index(sections, "阻塞")
    if idx is None:
        idx = _section_index(sections, "待办")
    if idx is not None:
        header, body = sections[idx]
        done = [ln for ln in body if CHECKED_TODO_RE.match(ln.strip())]
        if done:
            moved["已完成的待办"] = done
            sections[idx] = (header, [ln for ln in body if not CHECKED_TODO_RE.match(ln.strip())])
            if not over():
                return render(), moved

    # 阶段 3：决策砍到最新 3 条
    idx = _section_index(sections, "最近", "关键决策")
    if idx is not None:
        header, body = sections[idx]
        new_header, new_body, dropped = _compact_decisions(header, body)
        if dropped:
            moved["较早的决策"] = dropped
            sections[idx] = (new_header, new_body)
            if not over():
                return render(), moved

    # 挪完了仍然超线：也把能挪的交出去，由调用方决定写不写。
    # 不因为压不到线就一行都不挪：70 行能压到 55 也是实在的进步，一行不挪等于把人卡在 70 行。
    # 调用方用 fits 字段区分「压到了」和「压过了但没达标」。
    return render(), moved


def cmd_compact(state_dir: Path, dry_run: bool = False) -> dict:
    """state.md 超线时压缩（挪进 journal.md）。没超线什么都不做。"""
    state_file = state_dir / "state.md"
    if not state_file.is_file():
        raise ValueError("state.md 不存在，无从压缩")
    text = _read_text(state_file)
    n_lines = len(text.splitlines())
    base = {"lines": n_lines, "budget": STATE_MD_LINE_BUDGET, "dry_run": dry_run}
    if n_lines <= STATE_MD_LINE_BUDGET:
        return {**base, "compacted": False, "message": f"state.md {n_lines} 行，在预算内，不需要压缩"}

    new_text, moved = compact_state_text(text, STATE_MD_LINE_BUDGET)
    after_lines = len(new_text.splitlines())
    fits = after_lines <= STATE_MD_LINE_BUDGET
    if not moved:
        # 没有任何可挪的：不写任何文件，剩下的都是不能动的
        return {**base, "compacted": False, "fits": False, "lines_after": n_lines,
                "message": f"state.md {n_lines} 行超线，但没有任何可挪的内容（剩下的都是 Meta / 下一步动作 / "
                           f"未完成待办），需要人来看"}
    plan = {
        **base,
        "compacted": True,
        "fits": fits,
        "lines_after": after_lines,
        "moved": {k: len(v) for k, v in moved.items()},
        "moved_lines": moved,
        "message": (f"state.md {n_lines} 行超线，压缩到 {after_lines} 行，下沉内容见 journal.md" if fits else
                    f"state.md {n_lines} 行超线，能挪的都挪了，压到 {after_lines} 行，仍超预算 "
                    f"{after_lines - STATE_MD_LINE_BUDGET} 行；剩下的都是不能动的（Meta / 下一步动作 / 未完成待办），"
                    f"需要人来看"),
    }
    if dry_run:
        return plan

    _atomic_write(state_file, new_text)
    entry_lines = [
        f"## [{today()} 00:00] 整理: state.md 超线，下沉了以下内容",
        "",
    ]
    for name in ("较早的决策", "已完成的待办", "资料指针"):
        if name in moved:
            entry_lines.append(f"### {name}")
            entry_lines.extend(moved[name])
            entry_lines.append("")
    journal = state_dir / "journal.md"
    if journal.is_file():
        old = _read_text(journal)
        sep = "" if old.endswith("\n\n") else ("\n" if old.endswith("\n") else "\n\n")
        _atomic_write(journal, old + sep + "\n".join(entry_lines).rstrip("\n") + "\n")
    else:
        _atomic_write(journal, "\n".join(entry_lines).rstrip("\n") + "\n")
    return plan




def doctor(state_dir: Path, dry_run: bool = False) -> dict:
    """体检 + 自愈。程序管的字段直接修并报告；人写的内容不动；修不了的只报告。"""
    problems: list[dict] = []   # 需要人处理（程序修不了）
    fixes: list[dict] = []      # 程序已修（或 dry-run 下将要修）

    # 1. state.md 行数预算 —— 非dry-run时先自动压缩（只挪不删）；dry-run 只报告
    state_file = state_dir / "state.md"
    if state_file.is_file():
        n_lines = len(_read_text(state_file).splitlines())
        if n_lines > STATE_MD_LINE_BUDGET:
            if dry_run:
                plan = cmd_compact(state_dir, dry_run=True)
                target = plan.get("lines_after") if plan.get("compacted") else n_lines
                problems.append({
                    "check": "state.md 行数预算",
                    "detail": f"state.md 共 {n_lines} 行，超出 ≤{STATE_MD_LINE_BUDGET} 行预算；"
                              f"跑不带 --dry-run 的 doctor 会自动压缩（挪进 journal.md，只挪不删），"
                              f"预计压到 {target} 行",
                })
            else:
                plan = cmd_compact(state_dir, dry_run=False)
                if plan.get("fits"):
                    fixes.append({
                        "check": "state.md 行数预算",
                        "detail": f"state.md {n_lines} 行超线，已压缩到 {plan['lines_after']} 行，"
                                  f"下沉内容见 journal.md",
                    })
                else:
                    # 压过了但没达标也算修了一部分：如实说压到了多少、还差几行
                    problems.append({
                        "check": "state.md 行数预算",
                        "detail": plan["message"],
                    })
    else:
        problems.append({"check": "state.md 行数预算", "detail": "state.md 不存在"})

    # 2. 每个步骤目录都有 status.json —— 程序管，缺了就补最小可用的
    for d in list_feature_dirs(state_dir):
        status_file = d / "status.json"
        if not status_file.is_file():
            fixes.append({
                "check": "status.json 缺失",
                "detail": f"{d.name}/status.json 缺失，已按目录名生成最小状态文件",
                "path": str(status_file),
            })
            if not dry_run:
                write_status(d, {"feature": d.name, "stage": "unknown", "updated": today()})

    # 3. 步骤号重复 —— 只报告，目录合并涉及人写内容
    by_num: dict[int, list[str]] = {}
    for d in list_feature_dirs(state_dir):
        by_num.setdefault(int(STEP_DIR_RE.match(d.name).group(1)), []).append(d.name)  # type: ignore[union-attr]
    for num, names in sorted(by_num.items()):
        if len(names) > 1:
            problems.append({
                "check": "步骤号重复",
                "detail": f"S{num} 被多个目录占用: {', '.join(names)}；需人工合并",
            })

    # 4. 索引表与实际目录一致 —— 缺行 / 状态不一致由程序修；幽灵行只报告
    parsed = parse_index(state_dir)
    if parsed["header"] is None:
        problems.append({"check": "索引表", "detail": "features/README.md 里找不到步骤索引表头"})
    else:
        index_by_step = {r["step"]: r for r in parsed["rows"]}
        dirs_by_step = {f"S{STEP_DIR_RE.match(d.name).group(1)}": d for d in list_feature_dirs(state_dir)}  # type: ignore[union-attr]
        for step, d in dirs_by_step.items():
            row = index_by_step.get(step)
            if row is None:
                fixes.append({
                    "check": "索引缺行",
                    "detail": f"索引缺少 {step}（{d.name}），已补一行",
                })
                fresh = build_row_from_status(d)
                _mark_changed(fresh)
                parsed["rows"].append(fresh)
            elif not status_cell_matches(row["status"], str(load_status(d).get("stage", "unknown"))):
                stage = str(load_status(d).get("stage", "unknown"))
                fixes.append({
                    "check": "索引状态不一致",
                    "detail": f"{step} 索引状态「{row['status']}」与 status.json 的 stage={stage} 不一致，"
                              f"已改为「{merged_status_cell(row['status'], stage)}」（括号备注原样保留）",
                })
                row["status"] = merged_status_cell(row["status"], stage)
                _mark_changed(row)
        for step, row in index_by_step.items():
            if step not in dirs_by_step:
                problems.append({
                    "check": "索引幽灵行",
                    "detail": f"索引里的 {step}（{row['dir']}）没有对应目录；"
                              f"确认无用后可运行 `emstate.py sync-index` 清除",
                })
        if fixes and any(f["check"] in ("索引缺行", "索引状态不一致") for f in fixes):
            parsed["rows"].sort(key=lambda r: int(r["step"][1:]))
            if not dry_run:
                _write_text(state_dir / "features" / "README.md", render_index(parsed))

    return {
        "state_dir": str(state_dir),
        "dry_run": dry_run,
        "fixes": fixes,
        "problems": problems,
        "healthy": not problems,
    }


# ---------------------------------------------------------------------------
# 全局项目登记（~/.em/projects.json）
# ---------------------------------------------------------------------------

def register_project(project_root: Path, home: Path | None = None) -> dict:
    """把项目路径 + 最后活跃时间登记到 <home>/projects.json（默认 ~/.em/）。"""
    home = home or em_home()
    projects_file = home / PROJECTS_FILENAME
    data: dict = {"version": 1, "projects": []}
    if projects_file.is_file():
        try:
            loaded = _load_json(projects_file)
            if isinstance(loaded, dict) and isinstance(loaded.get("projects"), list):
                data = loaded
        except (json.JSONDecodeError, OSError):
            pass  # 登记表损坏时重建，不影响主流程
    path_str = str(project_root.resolve())
    now = datetime.now().isoformat(timespec="seconds")
    entries = [p for p in data["projects"] if isinstance(p, dict) and p.get("path") != path_str]
    name = project_root.resolve().name
    entries.append({"path": path_str, "name": name, "last_active": now})
    data["projects"] = entries
    _write_text(projects_file, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return {"path": path_str, "name": name, "last_active": now, "projects_file": str(projects_file)}


def list_projects(home: Path | None = None) -> dict:
    home = home or em_home()
    projects_file = home / PROJECTS_FILENAME
    if not projects_file.is_file():
        return {"projects": [], "projects_file": str(projects_file)}
    try:
        data = _load_json(projects_file)
    except (json.JSONDecodeError, OSError):
        return {"projects": [], "projects_file": str(projects_file), "error": "登记表损坏"}
    now = datetime.now()
    out = []
    for p in data.get("projects", []):
        if not isinstance(p, dict) or "path" not in p:
            continue
        days = None
        try:
            days = (now - datetime.fromisoformat(str(p.get("last_active")))).total_seconds() / 86400
        except ValueError:
            pass
        out.append({
            "path": p.get("path"),
            "name": p.get("name"),
            "last_active": p.get("last_active"),
            "idle_days": round(days, 2) if days is not None else None,
        })
    out.sort(key=lambda x: (x["idle_days"] is None, x["idle_days"] if x["idle_days"] is not None else 0))
    return {"projects": out, "projects_file": str(projects_file)}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _emit(result: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    for line in _human_lines(result):
        print(line)


def _human_lines(result: dict) -> list[str]:
    if "next" in result:
        return [f"下一个步骤号: S{result['next']}（最大现有号 + 1，废弃不复用）"]
    if "created" in result:
        lines = [f"✅ 已创建 {result['created']}",
                 f"  目录: {result['dir']}"]
        if result.get("index_updated"):
            lines.append("  索引: features/README.md 已加一行")
        st = result.get("state_md", {})
        lines.append(f"  state.md: {'已更新 ' + '/'.join(st['fields']) if st.get('updated') else st.get('reason', '未更新')}")
        return lines
    if "feature" in result and "stage" in result:
        return [f"✅ {result['feature']}: {result['old_stage']} → {result['stage']}"
                + ("" if result.get("readme_updated") else "（README 状态卡缺失，未更新）")]
    if "archived" in result:
        return [f"📦 已归档 {result['archived']} → {result['dest']}",
                f"  索引已移除 {result['index_row_removed']} 行"]
    if "removed_rows" in result:
        lines = []
        if result["removed_rows"]:
            lines.append("索引移除（无对应目录）: " + ", ".join(result["removed_rows"]))
        if result["added_rows"]:
            lines.append("索引新增: " + ", ".join(result["added_rows"]))
        if result["kept_rows"]:
            lines.append("索引保持: " + ", ".join(result["kept_rows"]))
        return lines or ["索引无变化"]
    if "fixes" in result:
        lines = []
        for f in result["fixes"]:
            lines.append(f"🔧 修复: [{f['check']}] {f['detail']}")
        for p in result["problems"]:
            lines.append(f"⚠️ 需人工处理: [{p['check']}] {p['detail']}")
        if not result["fixes"] and not result["problems"]:
            lines.append("✅ 体检通过，一切正常")
        if result["problems"]:
            lines.append(f"共 {len(result['problems'])} 项需要人工处理")
        return lines
    if "lines" in result and "compacted" in result:
        if not result["compacted"]:
            return [f"ℹ️ {result['message']}"]
        lines = [f"{'（dry-run 预演，未写文件）' if result['dry_run'] else '✅'} {result['message']}"]
        for name, n in result.get("moved", {}).items():
            lines.append(f"  下沉「{name}」{n} 行 → journal.md")
        return lines
    if "projects" in result:
        if not result["projects"]:
            return ["（还没有登记任何项目）"]
        lines = [f"登记过的项目（{len(result['projects'])} 个，按最近活跃排序）:"]
        for p in result["projects"]:
            idle = f"{p['idle_days']:.1f} 天" if p.get("idle_days") is not None else "未知"
            lines.append(f"  {p.get('name')}: {p.get('path')}  （{idle} 没动）")
        return lines
    return [json.dumps(result, ensure_ascii=False)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="emstate",
        description="EM-SKILL 状态记账程序（步骤号/创建/推进/归档/索引/体检/项目登记）",
    )
    parser.add_argument("--project-root", default=".", help="项目根目录（默认当前目录）")
    parser.add_argument("--state-dir", default=None, help="直接指定状态目录（默认自动查找 .em/ 或 .emv2/）")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    parser.add_argument("--em-home", default=None, help="覆盖全局登记目录（默认 ~/.em，可用 EM_HOME 环境变量）")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("next", help="分配下一个步骤号（最大号+1，不复用）")

    p_create = sub.add_parser("create", help="创建新步骤目录 + 状态卡 + status.json + 索引行 + state.md")
    p_create.add_argument("--slug", required=True, help="步骤短名（字母/数字/-/_），如 dual-core")
    p_create.add_argument("--goal", default="", help="一句话目标（写进状态卡与索引名称）")
    p_create.add_argument("--grade", default="std", choices=["light", "std", "deep"], help="档位（默认 std）")
    p_create.add_argument("--number", type=int, default=None, help="显式指定步骤号（默认自动分配）")

    p_advance = sub.add_parser("advance", help="推进步骤状态（status.json + README 状态卡）", aliases=["status"])
    p_advance.add_argument("step", help="步骤编号，如 S24 / 24 / S24-slug")
    p_advance.add_argument("--stage", required=True,
                           help="目标状态: planned / in_progress / verifying / completed / archived")
    p_advance.add_argument("--note", default=None, help="附注（写进状态卡状态格）")

    p_archive = sub.add_parser("archive", help="把步骤目录整体移到 history/features/ 并更新索引")
    p_archive.add_argument("step", help="步骤编号，如 S24")

    sub.add_parser("sync-index", help="以 features/*/status.json 为准重建索引表")

    p_doctor = sub.add_parser("doctor", help="体检 + 自愈（程序管的字段自动修，人写内容不动）")
    p_doctor.add_argument("--dry-run", action="store_true", help="只报告将要修什么，不写文件")

    p_compact = sub.add_parser("compact", help="state.md 超线时自动压缩（挪进 journal.md，只挪不删）")
    p_compact.add_argument("--dry-run", action="store_true", help="只报告将要挪什么、能压到多少行，不写文件")

    p_projects = sub.add_parser("projects", help="列出所有登记过的项目和多久没动")
    p_projects.add_argument("--em-home-override", default=None, help=argparse.SUPPRESS)

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0

    home = Path(args.em_home) if args.em_home else (Path(args.em_home_override) if getattr(args, "em_home_override", None) else None)

    # 全局项目登记：跑过本程序即登记（EM_HOME / --em-home 可覆盖，便于测试）
    try:
        register_project(Path(args.project_root), home=home)
    except OSError as exc:
        if not args.json:
            print(f"（全局登记失败，不影响本命令: {exc}）", file=sys.stderr)

    if args.command == "projects":
        result = list_projects(home=home)
        _emit(result, args.json)
        return 0

    state_dir = Path(args.state_dir).resolve() if args.state_dir else find_state_dir(Path(args.project_root))
    if state_dir is None or not state_dir.is_dir():
        print("❌ 找不到状态目录（.em/ 或 .emv2/）。请先 /em init，或用 --state-dir 指定。", file=sys.stderr)
        return 1

    try:
        if args.command == "next":
            result: dict = cmd_next(state_dir)
        elif args.command == "create":
            result = cmd_create(state_dir, args.slug, args.goal, args.grade, args.number)
        elif args.command in ("advance", "status"):
            result = cmd_advance(state_dir, args.step, args.stage, args.note)
        elif args.command == "archive":
            result = cmd_archive(state_dir, args.step)
        elif args.command == "sync-index":
            result = sync_index(state_dir)
        elif args.command == "doctor":
            result = doctor(state_dir, dry_run=args.dry_run)
        elif args.command == "compact":
            result = cmd_compact(state_dir, dry_run=args.dry_run)
        else:  # pragma: no cover
            parser.print_help()
            return 0
    except ValueError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 1

    _emit(result, args.json)
    # doctor / compact 遇到程序处理不了的问题时返回 1，方便脚本判断
    if args.command == "doctor" and result["problems"]:
        return 1
    if args.command == "compact" and result.get("fits") is False:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
