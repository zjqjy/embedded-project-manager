"""前言元数据：旧格式读得对，新格式写得稳。"""
from __future__ import annotations

import kb.frontmatter as fm


def meta_of(line: str):
    return fm.parse("---\n" + line + "\n---\nbody").meta


def test_reads_legacy_value_styles():
    assert meta_of("status: 快捕          # 快捕 / 待确认 / 已归档")["status"] == "快捕"
    assert meta_of("tags: [GLM, Coding Plan, sub2api, API中转]")["tags"] == ["GLM", "Coding Plan", "sub2api", "API中转"]
    assert meta_of("created: 2026-10-31")["created"] == "2026-10-31"  # 日期保持字符串
    assert meta_of("last_surfaced: null")["last_surfaced"] is None
    assert meta_of("surfaced_count: 0")["surfaced_count"] == 0
    assert meta_of("sensitive: true")["sensitive"] is True
    assert meta_of("title: '引号: 内有#号'")["title"] == "引号: 内有#号"


def test_block_list_joins_the_preceding_key():
    doc = fm.parse("---\ntags: [笔记本, 磁盘分工]\n  - Docker\n  - 备份\nstatus: 快捕\n---\nbody")
    assert doc.meta["tags"] == ["笔记本", "磁盘分工", "Docker", "备份"]
    assert doc.meta["status"] == "快捕"
    assert doc.warnings == []


def test_nested_dict_and_no_frontmatter():
    assert meta_of("origin: {project: em, step: S23-B}")["origin"] == {"project": "em", "step": "S23-B"}
    doc = fm.parse("# 没有前言\n\n正文")
    assert doc.meta == {} and doc.body.startswith("# 没有前言")


def test_new_format_is_written_plain_and_round_trips():
    meta = {
        "aliases": ["笔记本合盖后远程白屏"], "kind": "事实", "domain": "运维", "status": "候选",
        "created": "2026-11-26", "updated": "2026-11-26", "tags": ["rustdesk", "笔记本", "a, b", "123", "true"],
        "source": "AI提议", "origin": {"project": "embedded-project-manager", "step": "S23-B"},
        "sensitive": False, "applies_when": "Windows 合盖后走远程桌面时: 内屏被禁用",
    }
    text = fm.render(meta)
    assert "kind: 事实\n" in text
    assert 'tags: [rustdesk, 笔记本, "a, b", "123", "true"]\n' in text  # 该加引号的才加
    assert "origin: {project: embedded-project-manager, step: S23-B}\n" in text
    assert "sensitive: false\n" in text
    again = fm.parse(text)
    assert again.meta == meta and again.warnings == []
    assert fm.render(again.meta) == text  # 再写一次逐字相同


def test_quoting_rules():
    assert not fm._needs_quotes("事实")
    assert not fm._needs_quotes("embedded-project-manager")
    assert not fm._needs_quotes("2026-11-26")
    assert fm._needs_quotes("2026-11-26 10:00")  # 含冒号
    assert fm._needs_quotes("a, b")
    assert fm._needs_quotes("123")  # 不加引号读回来会变成数字
    assert fm._needs_quotes("true")
    assert fm._needs_quotes(" null")
    assert fm._needs_quotes(" 前后有空白 ")


def test_cjk_len_counts_only_han():
    assert fm.cjk_len("GLM Coding Plan Key 走错端点报 1113") == 5  # 走、错、端、点、报
    assert fm.cjk_len("ESP32") == 0
