"""命令行上的检索和读卡：kb search 与 kb read。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import git, run
from kb import config
from kb.signals import Signals
from kb.store import Draft, Store

WHITE = "合盖后远程白屏"
WHITE_BODY = "内屏被禁用后，远程会话拿不到可渲染的显示器。\n\n## 怎么判断\n\n设备管理器里内屏显示已禁用。\n\n## 解决\n\n开虚拟显示器，或插 HDMI 诱骗器。\n\n## 相关\n\n- [[别的卡]]"
TODAY = "2026-11-26"


@pytest.fixture
def library(vault: Path) -> Path:
    """三张卡：一张生效中（带小节），一张候选，一张被搁置的存疑卡。"""
    store = Store(config.load(vault))
    active = store.note(Draft(title=WHITE, body=WHITE_BODY, kind="事实", domain="运维"))
    store.note(Draft(title="剪线后面线太长", body="长度由夹线点和刀口的几何位置决定。", kind="事实", domain="嵌入式"))
    doubted = store.note(Draft(title="退役的白屏方案", body="改注册表强制启用内屏。", kind="事实", domain="运维"))
    store.transition(active.rel, "生效中")
    store.transition(doubted.rel, "存疑")
    return vault


def test_search_returns_the_matching_section_not_the_whole_card(library: Path):
    code, out, err = run(library, "search", "HDMI 诱骗器")
    assert code == 0 and err == ""
    assert out.startswith(f"1. {WHITE}  [生效中 · 事实 · 运维]")
    assert "「解决」：" in out and "开虚拟显示器" in out
    assert "设备管理器" not in out                     # 没命中的小节不带出来
    assert "[[别的卡]]" not in out                     # 「相关」里是链接，不当内容返回


def test_search_lists_the_other_sections_and_marks_unverified_cards(library: Path):
    code, out, _ = run(library, "search", "面线太长")
    assert code == 0 and "[候选 · 事实 · 嵌入式]" in out
    assert "尚未转正：内容可以用，但还没被验证过" in out
    assert "尚未转正" not in run(library, "search", "设备管理器")[1]   # 生效中的卡不带这句


def test_search_two_character_word_and_several_tokens(library: Path):
    out = run(library, "search", "白屏")[1]
    assert out.startswith(f"1. {WHITE}") and "退役的白屏方案" not in out   # 存疑卡不在第一层
    both = run(library, "search", "白屏", "--all")[1]
    assert "退役的白屏方案" in both and "[存疑" in both
    assert WHITE in run(library, "search", "内屏 显示器")[1]                 # 多个词分别命中同一张卡


def test_search_tells_you_when_it_had_to_widen(library: Path):
    code, out, _ = run(library, "search", "注册表")
    assert code == 0
    assert "生效中和候选里没有，以下来自存疑和历史（是被搁置的卡）" in out and "退役的白屏方案" in out


def test_search_says_so_plainly_when_nothing_matches_and_records_the_gap(library: Path):
    code, out, _ = run(library, "search", "量子纠缠")
    assert code == 0
    assert "库里没有找到「量子纠缠」" in out and "换个说法再试一次" in out and "已记下这个缺口" in out
    assert Signals(config.load(library)).gaps()[0]["q"] == "量子纠缠"


def test_search_offers_nearby_cards_but_says_they_are_not_the_answer(library: Path):
    # 「合上盖子屏幕不亮」：词对不上卡里的「合盖后远程白屏」，但大部分字对得上
    code, out, err = run(library, "search", "合上盖子屏幕不亮")
    assert code == 0 and err == ""
    assert "库里没有找到「合上盖子屏幕不亮」" in out
    assert "相近，但不是答案" in out and f"（相近，不是答案）" in out
    assert WHITE in out and "已记下这个缺口" in out
    assert Signals(config.load(library)).gaps()[0]["q"] == "合上盖子屏幕不亮"      # 相近不等于找到了，仍是缺口


def test_search_with_variants_finds_what_the_words_miss(library: Path):
    store = Store(config.load(library))
    store.note(Draft(title="内网穿透的两种做法", body="frp 隧道适合有公网服务器的情况。", kind="做法", domain="运维",
                     applies_when="要从外网访问内网的机器"))
    assert "没有找到「反向代理」" in run(library, "search", "反向代理")[1]
    out = run(library, "search", "反向代理", "--variants", "frp,隧道")[1]
    assert "内网穿透的两种做法" in out and "没有找到" not in out


def test_search_refuses_a_domain_no_card_has(library: Path):
    code, out, err = run(library, "search", "白屏", "--domain", "不存在")
    assert code == 1 and "没有一张卡标着领域「不存在」" in err and "现在有的领域：嵌入式、运维" in err
    assert Signals(config.load(library)).gaps() == []          # 这不是知识库缺东西，不记缺口
    assert run(library, "search", "白屏", "--domain", "运维")[0] == 0


def test_search_limit_and_the_note_about_what_is_left_out(library: Path):
    store = Store(config.load(library))
    store.note(Draft(title="白屏排查", body="先确认内屏状态。", kind="事实", domain="运维"))
    store.note(Draft(title="白屏复盘", body="合盖后出现白屏。", kind="事实", domain="运维"))
    out = run(library, "search", "白屏", "--limit", "2")[1]
    assert out.count("\n2. ") == 1 and "另有" in out and "没列出" in out
    assert "另有" not in run(library, "search", "白屏", "--limit", "10")[1]


def test_search_json_gives_the_fields_a_caller_needs(library: Path):
    code, out, _ = run(library, "search", "HDMI 诱骗器", "--json")
    data = json.loads(out)
    assert code == 0 and data["layer"] == 1 and data["widened_to"] == "" and data["asked_before"] == 1
    hit = data["hits"][0]
    assert (hit["title"], hit["status"], hit["heading"], hit["exact"]) == (WHITE, "生效中", "解决", True)
    assert "虚拟显示器" in hit["text"] and "设备管理器" not in hit["text"]
    code, out, _ = run(library, "search", "量子纠缠", "--json")
    data = json.loads(out)
    assert data["hits"] == [] and data["nearby"] == [] and data["layer"] == 3


def test_search_warns_when_the_same_question_keeps_coming_back(library: Path):
    for _ in range(2):
        run(library, "search", "白屏")
    out = run(library, "search", "白屏")[1]
    assert "这个问题问过 3 次了" in out
    assert "问过" not in run(library, "search", "设备管理器")[1]


def test_read_default_shows_the_opening_and_names_the_other_sections(library: Path):
    code, out, err = run(library, "read", WHITE)
    assert code == 0 and err == ""
    assert out.startswith(f"# {WHITE}  [生效中 · 事实 · 运维]\n\n内屏被禁用后")
    assert "设备管理器" not in out and "虚拟显示器" not in out
    assert "其他小节：怎么判断、解决、相关" in out and "--section" in out and "--full" in out


def test_read_one_section_including_the_links_section(library: Path):
    out = run(library, "read", WHITE, "--section", "怎么判断")[1]
    assert out.startswith(f"# {WHITE}") and "## 怎么判断" in out and "设备管理器" in out and "虚拟显示器" not in out
    out = run(library, "read", WHITE, "--section", "解决")[1]
    assert "虚拟显示器" in out and "设备管理器" not in out
    out = run(library, "read", WHITE, "--section", "相关")[1]           # 「相关」能读，只是不参与检索
    assert "## 相关" in out and "[[别的卡]]" in out
    assert run(library, "read", WHITE, "--section", "判断")[0] == 0      # 小节名可以只写一部分


def test_read_whole_card_and_the_errors_you_can_make(library: Path):
    out = run(library, "read", WHITE, "--full")[1]
    assert out.startswith("---\naliases:") and "设备管理器" in out and "虚拟显示器" in out
    assert out == run(library, "show", WHITE)[1]                          # show 就是 read --full
    code, _, err = run(library, "read", WHITE, "--section", "不存在的小节")
    assert code == 1 and "没有叫「不存在的小节」的小节" in err and "它有：怎么判断、解决、相关" in err
    code, _, err = run(library, "read", WHITE, "--full", "--section", "解决")
    assert code == 1 and "只能用一个" in err


def test_searching_never_dirties_the_vault(library: Path):
    before_commits = git(library, "rev-list", "--count", "HEAD")
    run(library, "search", "白屏")
    run(library, "search", "量子纠缠")
    run(library, "read", WHITE)
    assert git(library, "status", "--porcelain") == ""                     # 信号存在 vault 之外
    assert git(library, "rev-list", "--count", "HEAD") == before_commits
    signals = Signals(config.load(library))
    assert signals.path.is_file() and not signals.path.is_relative_to(library)
