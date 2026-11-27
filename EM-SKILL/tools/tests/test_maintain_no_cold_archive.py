"""自维护不再按「被搜到几次」归档快捕卡。

这条规则去掉的直接原因：检索不再往卡片上回写 surfaced_count 之后，每张卡的这个数永远是 0，
而旧规则是「为 0 且满 30 天就归档」。两件事合起来，87 张旧快捕卡会在满 30 天后被整批收走，
这和用户定下的「旧快捕卡留在原处当候选」正好相反。
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "vault"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import capture  # noqa: E402
import distill  # noqa: E402


def _card(vault: Path, name: str, created: str, status: str, surfaced: int) -> Path:
    path = vault / "08_快捕" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\ntitle: {path.stem}\nstatus: {status}\ncreated: {created}\nsurfaced_count: {surfaced}\n---\n"
        f"# {path.stem}\n\n内容。\n", encoding="utf-8")
    return path


def test_capture_cards_are_never_archived_for_not_being_searched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    old = dt.date.today() - dt.timedelta(days=90)
    never_searched = _card(vault, "a.md", old.isoformat(), "快捕", 0)       # 从没被搜到，早就过了天数
    searched_a_lot = _card(vault, "b.md", old.isoformat(), "快捕", 9)
    monkeypatch.setattr(distill, "HOME_EM", tmp_path / "em")
    rep = distill.maintain(vault, dict(distill.DEFAULTS))
    assert rep == {"archived_backlog": 0}
    assert never_searched.is_file() and searched_a_lot.is_file(), "快捕卡不能因为没被搜到而被归档"


def test_only_the_backlog_rule_is_left(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    old = dt.date.today() - dt.timedelta(days=90)
    backlog = _card(vault, "old.md", old.isoformat(), "待确认", 0)
    fresh = _card(vault, "new.md", dt.date.today().isoformat(), "待确认", 0)
    moved: list[Path] = []
    monkeypatch.setattr(capture, "archive_card", lambda v, p: moved.append(p) or True)
    monkeypatch.setattr(capture, "git_commit", lambda v, m: None)
    monkeypatch.setattr(distill, "HOME_EM", tmp_path / "em")
    rep = distill.maintain(vault, dict(distill.DEFAULTS))
    assert moved == [backlog] and fresh.is_file(), "积压满 30 天的待确认卡仍然归档，这条规则没动"
    assert rep == {"archived_backlog": 1}


def test_the_removed_config_and_report_fields_are_gone() -> None:
    # 只查确定该消失的名字。surfaced_count 还出现在说明「为什么去掉」的注释里，
    # 「代码不再读它」这件事由上面两条行为测试守着，不靠搜字符串。
    source = (TOOLS / "distill.py").read_text(encoding="utf-8")
    assert "archived_cold" not in source and "archive_min_days" not in source and "SUGGEST_P" not in source
    assert "archive_min_days" not in json.dumps(distill.DEFAULTS)
    assert not hasattr(distill, "SUGGEST_P")
