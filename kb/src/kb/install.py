"""kb install — 一条命令装好知识库，并给各平台分发薄说明与 MCP 配置（S23-F）。

默认 dry-run：只列出会对每个平台做什么、还差什么，不动任何文件。
--apply 才真做；每动一样报告一样；覆盖或合并前先把原文件备份成 <名字>.bak-<时间戳>。
装过再装是安全的：说明文件是覆盖，MCP 配置是合并（只动 kb 自己那一项），pip 装过会报「已满足」。

平台根目录默认是用户主目录下的 .claude / .zcode / .codex / .gemini；
--root-base <目录> 可整体换到别处（测试、便携），也可用 --<平台>-root 单独指定。

DSH 不装到别的目录：它直接用本仓库，仓库里的 skills/kb/SKILL.md 就是给它的薄说明。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import subprocess
import sys
from pathlib import Path

KB_PROJECT_DIR = Path(__file__).resolve().parents[2]  # .../kb（含 pyproject.toml）

MCP_COMMAND = "kb-mcp"
SKILL_NAME = "kb"

# 四个平台的技能根目录（主目录下的名字）。目录结构一致：<根>/skills/<技能名>/SKILL.md
PLATFORMS = {"claude": ".claude", "zcode": ".zcode", "codex": ".codex", "gemini": ".gemini"}


def claude_user_config(root: Path) -> Path:
    """Claude Code 的用户级配置：和 .claude/ 并列的 <主目录>/.claude.json。

    注意文件名带点。不是 ~/.claude/ 里的文件，也不是不带点的 claude.json。
    从 root 反推而不是直接取 Path.home()：测试会把 root 指到临时目录，
    配置路径必须跟着走，否则测试会写到真实的 ~/.claude.json。
    清单和真正写入都用这一个函数，免得清单说一个地方、实际写到另一个地方。
    """
    return root.parent / ".claude.json"

THIN_SKILL_MD = f"""---
name: {SKILL_NAME}
description: 本机知识库（Markdown 知识卡）。检索先于记忆：答问题、恢复项目、动手之前先搜库。
---

# kb 知识库（薄说明）

只讲什么时候调哪个命令；规则（状态流转、四项检查、转正条件）都在程序里，不用背。

| 时候 | 命令 |
|------|------|
| 恢复项目、回答问题、动手前查先例 | `kb search "问题"`；搜不到时换说法再搜（--variants 加同义词、英文术语、报错原文） |
| search 给的小节不够用 | `kb read <卡> --section <小节>`；确需全文加 --full |
| 用户主动说「记一下」 | `kb note --in 草稿.json`（UTF-8 JSON：title body kind domain tags origin） |
| 对话里出现可复用结论而用户没提 | `kb propose --in 草稿.json`，之后请用户 `kb review` 批量点头 |
| 批量确认提议 | `kb review` 看；`kb review --accept <序号>` 收、`--reject <序号>` 丢 |
| 验证通过、确认某条知识这次确实有用 | `kb valid <卡> --origin "project=<项目名>,step=S<N>"` |

EM 项目里调用 note / propose / valid 一律带 `origin=project=<名>,step=S<N>`（出处回链）。
装了 MCP（kb-mcp）的平台同样能力以工具提供：search / read / note / propose / review。
"""


def _backup(path: Path) -> Path | None:
    """覆盖/合并前备份原文件，备份放在同目录、带时间戳后缀。"""
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = path.with_name(path.name + f".bak-{stamp}")
    shutil.copy2(path, target)
    return target


# ---------------------------------------------------------------- MCP 配置

def _merge_codex_toml(text: str) -> str:
    """把 [mcp_servers.kb] 合并进 config.toml 的文本；已有这段就整段替换，别的段落不动。"""
    header = f"[mcp_servers.{SKILL_NAME}]"
    block = [header, f'command = "{MCP_COMMAND}"', "args = []"]
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.strip() == header), None)
    if start is None:
        return (text.rstrip("\n") + "\n\n" if text.strip() else "") + "\n".join(block) + "\n"
    end = next((j for j in range(start + 1, len(lines)) if lines[j].lstrip().startswith("[")), len(lines))
    return "\n".join(lines[:start] + block + lines[end:]) + "\n"


def _merge_json_server(path: Path) -> None:
    """把 mcpServers.kb 合并进一个 JSON 配置文件；只动 kb 自己那一项。"""
    obj: dict = {}
    if path.is_file():
        obj = json.loads(path.read_text(encoding="utf-8-sig"))
    servers = obj.setdefault("mcpServers", {})
    servers[SKILL_NAME] = {"command": MCP_COMMAND, "args": []}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- 主流程

def _roots(args) -> dict[str, Path]:
    base = Path(args.root_base).expanduser() if args.root_base else Path.home()
    out = {}
    for name, dirname in PLATFORMS.items():
        override = getattr(args, f"{name}_root", None)
        out[name] = Path(override).expanduser() if override else base / dirname
    return out


def _survey(roots: dict[str, Path]) -> dict[str, dict]:
    """看每个平台现在装了什么：旧版 EM-SKILL 的安装副本、已有的 kb 说明。只看，不动。"""
    out = {}
    for name, root in roots.items():
        skills = root / "skills"
        out[name] = {
            "root": str(root),
            "old_em_skill": (skills / "EM-SKILL").is_dir(),
            "kb_skill": (skills / SKILL_NAME / "SKILL.md").is_file(),
            "root_exists": root.is_dir(),
        }
    return out


def _report_existing(lines: list[str], survey: dict[str, dict]) -> None:
    lines.append("检测上一次安装留下的东西（只报告，不删）：")
    found = False
    for name, info in survey.items():
        if info["old_em_skill"]:
            found = True
            lines.append(f"  - [{name}] 有旧版 EM-SKILL 安装副本：{Path(info['root']) / 'skills' / 'EM-SKILL'}（程序不清理，要删请人工处理）")
    if not found:
        lines.append("  - 没有发现旧版 EM-SKILL 的安装副本")


def _manual_notes(lines: list[str], roots: dict[str, Path]) -> None:
    lines.append("还差什么，需要手动做：")
    lines.append("  - [zcode] 它的 MCP 配置文件位置和格式没有可靠依据，本程序不写。"
                 f"如 ZCode 支持 MCP，请在其配置里把 kb-mcp 注册成工具（命令：{MCP_COMMAND}）")
    lines.append(f"  - [全部] kb 命令要在 PATH 上（pip --user 装完可能在用户 Scripts 目录，缺就手动加）")
    lines.append("  - [DSH] 不需要装到别的目录：它直接用本仓库，仓库里的 skills/kb/SKILL.md 就是薄说明；"
                 "按 DSH 的 plugin 机制把这个仓库/该说明接进 profile 由负责人处理")


def run(args) -> tuple[int, list[str], dict]:
    """执行 kb install。返回（退出码，输出行，结构化数据）。dry-run 不写任何文件。"""
    lines: list[str] = []
    data: dict = {"mode": "apply" if args.apply else "dry-run"}
    roots = _roots(args)
    survey = _survey(roots)
    data["platforms"] = survey

    lines.append(f"kb install（{'--apply，会动文件' if args.apply else 'dry-run，不改任何文件'}）")
    lines.append("")

    # 1) 装 kb 命令本身
    if args.pip == "skip":
        lines.append("[pip] 跳过（--pip skip；假定 kb 已在 PATH 上）")
    elif not args.apply:
        how = f"pip install --user {KB_PROJECT_DIR}" if args.pip == "user" else f"pipx install {KB_PROJECT_DIR}"
        lines.append(f"[pip] 将执行：{how}（让 kb / kb-mcp 在 PATH 上）")
    else:
        if args.pip == "user":
            cmd = [sys.executable, "-m", "pip", "install", "--user", str(KB_PROJECT_DIR)]
        else:
            cmd = ["pipx", "install", str(KB_PROJECT_DIR)]
        done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok = done.returncode == 0
        tail = (done.stdout or done.stderr or "").strip().splitlines()
        lines.append(f"[pip] {'完成' if ok else '失败'}：{' / '.join(tail[-2:]) if tail else ''}")
        data["pip_ok"] = ok

    lines.append("")

    # 2) 各平台：薄说明 + MCP 配置
    for name, root in roots.items():
        info = survey[name]
        actions: list[str] = []
        skill_path = root / "skills" / SKILL_NAME / "SKILL.md"
        if info["kb_skill"]:
            actions.append(f"覆盖薄说明 {skill_path}")
        else:
            actions.append(f"写入薄说明 {skill_path}")
        if name == "codex":
            cfg_path = root / "config.toml"
            actions.append(f"把 [mcp_servers.{SKILL_NAME}] 合并进 {cfg_path}（只动 kb 那段，改前备份）")
        elif name == "gemini":
            actions.append(f"把 mcpServers.{SKILL_NAME} 合并进 {root / 'settings.json'}（只动 kb 那项，改前备份）")
        elif name == "claude":
            actions.append(f"把 mcpServers.{SKILL_NAME} 合并进 {claude_user_config(root)}"
                           "（Claude Code 用户级 MCP 配置；只动 kb 那项，改前备份）")
        else:  # zcode
            actions.append("MCP 配置：不写（格式未查证），见下方「还差什么」")
        lines.append(f"[{name}] 根目录 {root}" + ("" if info["root_exists"] else "（目录还不存在，--apply 时会建）"))
        for action in actions:
            lines.append(f"  - {action}")

        if not args.apply:
            continue
        if skill_path.exists():
            backup = _backup(skill_path)
            lines.append(f"  · 已备份原说明 → {backup}")
        skill_path.parent.mkdir(parents=True, exist_ok=True)
        skill_path.write_text(THIN_SKILL_MD, encoding="utf-8")
        lines.append(f"  · 已写入：{skill_path}")

        if name == "codex":
            cfg_path = root / "config.toml"
            cfg_path.parent.mkdir(parents=True, exist_ok=True)
            if cfg_path.exists():
                lines.append(f"  · 已备份 → {_backup(cfg_path)}")
                cfg_path.write_text(_merge_codex_toml(cfg_path.read_text(encoding="utf-8-sig")), encoding="utf-8")
            else:
                cfg_path.write_text(_merge_codex_toml(""), encoding="utf-8")
            lines.append(f"  · 已合并 MCP 配置：{cfg_path}")
        elif name == "gemini":
            cfg_path = root / "settings.json"
            if cfg_path.exists():
                lines.append(f"  · 已备份 → {_backup(cfg_path)}")
            _merge_json_server(cfg_path)
            lines.append(f"  · 已合并 MCP 配置：{cfg_path}")
        elif name == "claude":
            cfg_path = claude_user_config(root)
            if cfg_path.exists():
                lines.append(f"  · 已备份 → {_backup(cfg_path)}")
            _merge_json_server(cfg_path)
            lines.append(f"  · 已合并 MCP 配置：{cfg_path}")
        lines.append("")

    lines.append("")
    _report_existing(lines, survey)
    lines.append("")
    _manual_notes(lines, roots)
    data["manual_notes"] = True
    return 0, lines, data


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--apply", action="store_true", help="真做。不加只列出会做什么、还差什么")
    parser.add_argument("--root-base", help="各平台技能根的父目录（默认用户主目录）；测试用")
    for name in PLATFORMS:
        parser.add_argument(f"--{name}-root", help=f"{name} 技能根目录，覆盖默认")
    parser.add_argument("--pip", choices=("user", "pipx", "skip"), default="user",
                        help="怎么装 kb 命令本身：pip --user（默认）/ pipx / skip（已装时用）")
