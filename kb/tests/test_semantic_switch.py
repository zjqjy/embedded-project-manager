"""语义检索的开关：默认关闭时一切照旧；打开时明确说还没接上，而不是悄悄忽略。"""
from __future__ import annotations

from pathlib import Path

import pytest

from kb import config
from kb.search import Search
from kb.store import Draft, Invalid, Store


def write_setting(vault: Path, line: str) -> None:
    path = vault / ".kb" / "config.toml"
    path.write_text(path.read_text(encoding="utf-8") + "\n" + line + "\n", encoding="utf-8")


def test_off_by_default_and_then_everything_works_as_usual(vault: Path):
    cfg = config.load(vault)
    assert cfg.semantic is False and "semantic" not in cfg.warnings
    store = Store(cfg)
    store.note(Draft(title="合盖后远程白屏", body="内屏被禁用后，远程会话拿不到显示器。", kind="事实", domain="运维"))
    assert Search(store, signals=False).search("白屏").found


def test_turning_it_on_is_read_and_makes_search_say_so(vault: Path):
    write_setting(vault, "semantic = true")
    cfg = config.load(vault)
    assert cfg.semantic is True and cfg.warnings == ()            # 是认识的键，不算未知
    with pytest.raises(Invalid, match="还没接上模型"):
        Search(Store(cfg), signals=False).search("白屏")


def test_a_wrong_value_is_an_error_not_a_silent_fallback(vault: Path):
    write_setting(vault, 'semantic = "yes"')
    with pytest.raises(config.ConfigError, match="true 或 false"):
        config.load(vault)
