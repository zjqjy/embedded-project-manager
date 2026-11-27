# -*- coding: utf-8 -*-
"""提交信息一律用平常的话写：不带 AI 前缀、不带工具/步骤标识；检索不产生提交。"""
from __future__ import annotations

import re
from pathlib import Path

VAULT_TOOLS = Path(__file__).resolve().parents[1] / "vault"

# 四处落提交信息的文件（distill.py 里有两处；search.py 的那处应已删掉）
COMMIT_FILES = ("distill.py", "capture.py")

GIT_COMMIT_CALL = re.compile(r"git_commit\(([^)]*)\)")


def commit_message_args(text: str) -> list[str]:
    """git_commit(...) 调用里的信息实参（只看调用行，不碰 docstring）。"""
    out = []
    for m in GIT_COMMIT_CALL.finditer(text):
        out.append(m.group(1))
    return out


def test_no_ai_prefix_or_tool_tag_in_commit_messages():
    for name in COMMIT_FILES:
        text = (VAULT_TOOLS / name).read_text(encoding="utf-8")
        calls = commit_message_args(text)
        assert calls, f"{name} 里没找到 git_commit 调用，测试对象可能变了"
        for args in calls:
            assert "AI:" not in args, f"{name} 提交信息带 AI 前缀：{args}"
            assert not re.search(r"（S\d+）|（/em\s\w+）", args), f"{name} 提交信息带工具/步骤标识：{args}"


def test_search_produces_no_commit():
    text = (VAULT_TOOLS / "search.py").read_text(encoding="utf-8")
    assert "git_commit" not in text, "search.py 里不应再有 git_commit 调用"
    assert not re.search(r"""\["git",\s*"-C",[\s\S]{0,200}"commit""", text), "search.py 里不应再有 git commit 子进程调用"
