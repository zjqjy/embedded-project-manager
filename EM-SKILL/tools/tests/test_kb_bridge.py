"""S23-F 互通验收：EM 命令文档确实指向 kb；蒸馏钩子的写入走 kb propose（失败回退快捕）。

从仓库根跑：python -m pytest EM-SKILL/tools/tests/test_kb_bridge.py -q
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
COMMANDS = ROOT / "EM-SKILL" / "commands"
KB_SRC = ROOT / "kb" / "src"
if str(KB_SRC) not in sys.path:
    sys.path.insert(0, str(KB_SRC))

from kb import config as kb_config  # noqa: E402
from kb.signals import Signals  # noqa: E402


# ---------------------------------------------------------------- 文档关键词

def _text(name: str) -> str:
    return (COMMANDS / name).read_text(encoding="utf-8")


def test_rec_uses_kb_search():
    text = _text("rec.md")
    assert "kb search" in text, "rec 必须用 kb search 检索与当前步骤相关的卡"


def test_verify_marks_valid():
    text = _text("verify.md")
    assert "kb valid" in text, "verify 通过时必须执行 kb valid"
    assert "--origin" in text and "project=" in text and "step=" in text, "kb valid 必须带出处回链"
    assert "永远不会转正" in text, "必须写明不做这一步的后果"


def test_note_and_ask_go_through_kb():
    note = _text("note.md")
    assert "kb note --in" in note, "note 落卡必须走 kb note"
    assert "kb propose --in" in note, "AI 主动提议必须走 kb propose"
    assert '"project"' in note and '"step"' in note, "note 必须带 origin 出处"
    ask = _text("ask.md")
    assert "kb search" in ask and "--variants" in ask, "ask 检索必须走 kb search 带变体"


# ---------------------------------------------------------------- 蒸馏钩子改指向

@pytest.fixture
def distill(tmp_path, monkeypatch):
    """假 HOME 下导入 distill，避免碰真实的 ~/.em。"""
    home = tmp_path / "home"
    home.mkdir()
    for var in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(var, str(home))
    tools_vault = ROOT / "EM-SKILL" / "tools" / "vault"
    monkeypatch.syspath_prepend(str(tools_vault))
    for name in list(sys.modules):
        if name in ("distill", "capture", "triage", "em_config"):
            del sys.modules[name]
    import distill
    return distill


def _make_kb_vault(tmp_path, monkeypatch) -> Path:
    vault = tmp_path / "vault"
    vault.mkdir()
    monkeypatch.setenv(kb_config.USER_CONFIG_ENV, str(tmp_path / "no-user-config.toml"))
    monkeypatch.delenv(kb_config.VAULT_ENV, raising=False)
    monkeypatch.setenv("KB_TODAY", "2026-11-27")
    monkeypatch.setattr(Signals, "_default_root", staticmethod(lambda: tmp_path / "signals"))
    kb_config.init(vault)
    return vault


def test_distill_writes_kb_proposal(distill, tmp_path, monkeypatch):
    vault = _make_kb_vault(tmp_path, monkeypatch)
    ok = distill.kb_propose(vault, "GPIO 矩阵死锁的根因", "上拉缺失导致扫描列互相干扰。", ["esp32"], "踩坑排查")
    assert ok is True, "kb 已初始化时应写成一条提议"
    inbox = vault / ".kb" / "inbox"
    proposals = [p for p in inbox.glob("*.md") if not p.name.startswith(".")]
    assert len(proposals) == 1
    body = proposals[0].read_text(encoding="utf-8")
    assert "project" in body and "对话蒸馏" in body


def test_distill_falls_back_without_kb_vault(distill, tmp_path):
    plain = tmp_path / "plain"  # 没有 .kb/ 配置的目录
    plain.mkdir()
    ok = distill.kb_propose(plain, "标题", "正文", [], "踩坑排查")
    assert ok is False, "vault 未初始化时应返回 False 让调用方回退快捕"
