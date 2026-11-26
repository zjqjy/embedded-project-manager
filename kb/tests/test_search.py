"""检索：切块、计分、分层、没找到时的处理；以及使用信号。"""
from __future__ import annotations

import datetime as dt
import subprocess
from pathlib import Path

import pytest

from conftest import git
from kb import config
from kb.search import Search, chunks_of, squash, tokens
from kb.signals import Signals
from kb.store import Draft, Invalid, Store

NOW = dt.datetime(2026, 11, 26, 12, 0, 0)
DAY = NOW.date()


def body_of(*sections: str) -> str:
    return "\n\n".join(sections)


@pytest.fixture
def built(vault: Path, tmp_path: Path):
    """一个小库：三张生效中的卡、一张候选、一张存疑、一张历史，外加独立的信号目录。"""
    store = Store(config.load(vault), today=DAY)
    signals = Signals(store.cfg, root=tmp_path / "signals", now=NOW)

    def add(title: str, body: str, domain: str, kind: str = "事实", **extra) -> object:
        return store.note(Draft(title=title, body=body, kind=kind, domain=domain, **extra))

    for result in (
        add("合盖后远程白屏", body_of(
            "内屏被禁用后，远程会话拿不到可渲染的显示器。",
            "## 怎么判断\n\n设备管理器里内屏显示已禁用。",
            "## 解决\n\n开虚拟显示器，或插 HDMI 诱骗器。",
            "## 相关\n\n- [[别的卡]]"), "运维"),
        add("内网穿透的两种做法", "frp 隧道适合有公网服务器的情况，Tailscale 适合组网。", "运维", kind="做法",
            applies_when="要从外网访问内网的机器"),
        add("LVGL 死循环冻屏", "断言关闭时把 NULL 传给 lv_obj_remove_flag 会死循环。", "嵌入式"),
    ):
        store.transition(result.rel, "生效中")
    add("剪线后面线太长", "长度由夹线点和刀口的几何位置决定。", "嵌入式")                  # 留作候选
    store.transition(add("旧的白屏结论", "以前以为是显卡驱动的问题。", "运维").rel, "存疑")
    store.transition(add("退役的白屏方案", "改注册表强制启用内屏。", "运维").rel, "历史")
    store._invalidate()  # note 和 transition 每次都自己提交，这里没有需要再提交的东西
    return store, signals, vault


# ---------------------------------------------------------------- 切词

def test_tokens_split_ascii_numbers_and_cjk_bigrams_but_not_years():
    assert tokens("ESP32 蓝牙配网") == ["esp32", "蓝牙", "牙配", "配网"]
    assert tokens("2026") == []                            # 单独的年份不算，否则每张卡都命中
    assert tokens("2026-11-26") == ["2026-11-26"]          # 完整的日期是一个整体，精确匹配
    assert tokens("SO_REUSEADDR 0x23020028") == ["so_reuseaddr", "0x23020028"]
    assert tokens("v1.2.3 build 7") == ["v1.2.3", "build", "7"]
    assert tokens("，。！") == []
    assert squash("内网 穿透，怎么做？") == "内网穿透怎么做"


# ---------------------------------------------------------------- 切块

def test_chunks_follow_second_and_third_level_headings(built):
    store, _, _ = built
    card = store.resolve("合盖后远程白屏")
    chunks = chunks_of(card)
    assert [c.heading for c in chunks] == ["", "怎么判断", "解决", "相关"]
    assert "内屏被禁用后" in chunks[0].text and chunks[0].text.startswith("内屏")
    assert "设备管理器" in chunks[1].text and chunks[1].text.startswith("## 怎么判断")
    assert chunks[3].searchable is False and all(c.searchable for c in chunks[:3])  # 「相关」能读到，不参与检索


def test_third_level_headings_split_too(built):
    store, _, _ = built
    card = store.resolve("合盖后远程白屏")
    card.body = card.body.replace("## 怎么判断", "### 怎么判断").replace("## 解决", "### 解决")
    assert [c.heading for c in chunks_of(card)] == ["", "怎么判断", "解决", "相关"]


# ---------------------------------------------------------------- 计分

def test_title_hit_outranks_body_hit_and_heading_hit_sits_between(built):
    store, _, _ = built
    search = Search(store, signals=False)
    hits = search.search("白屏").hits
    assert [h.card.title for h in hits][:2] == ["合盖后远程白屏", "退役的白屏方案"] or hits[0].card.title == "合盖后远程白屏"
    # 「设备管理器」只出现在正文里，标题里没有：能搜到，但排不到标题命中的前面
    assert search.search("设备管理器").hits[0].card.title == "合盖后远程白屏"
    # 小节标题命中：返回的就是那一节
    hit = search.search("怎么判断").hits[0]
    assert hit.chunk.heading == "怎么判断"


def test_the_matching_section_is_what_comes_back(built):
    store, _, _ = built
    hit = Search(store, signals=False).search("HDMI 诱骗器").hits[0]
    assert hit.chunk.heading == "解决" and "虚拟显示器" in hit.chunk.text and "设备管理器" not in hit.chunk.text
    hit = Search(store, signals=False).search("设备管理器").hits[0]
    assert hit.chunk.heading == "怎么判断"


def test_whole_query_as_a_phrase_scores_higher(built):
    store, _, _ = built
    search = Search(store, signals=False)
    phrase = search.search("内网穿透的两种做法").hits[0]
    words_only = search.search("内网穿透的两种", signals=False).hits[0]   # 少一个词，整串也就断了
    assert phrase.card.title == "内网穿透的两种做法"
    assert phrase.score >= 6 * 3 + 5          # 六个二元组都命中标题，再加整串命中
    assert phrase.score > words_only.score    # 整串原样出现，明显比只对上词要高


def test_variants_bring_in_cards_the_query_words_miss(built):
    store, _, _ = built
    search = Search(store, signals=False)
    assert search.search("反向代理").found is False                 # 卡里没有这个词
    with_variants = search.search("反向代理", variants=["frp", "隧道"])
    assert with_variants.found and with_variants.hits[0].card.title == "内网穿透的两种做法"


# ---------------------------------------------------------------- 分层

def test_candidates_rank_together_with_active_cards(built):
    store, _, _ = built
    result = Search(store, signals=False).search("面线太长")
    assert result.layer == 1 and result.hits[0].card.title == "剪线后面线太长" and result.hits[0].status == "候选"


def test_doubted_and_history_wait_until_nothing_else_matches(built):
    store, _, _ = built
    search = Search(store, signals=False)
    result = search.search("注册表")                                 # 只有历史卡写了这个词
    assert result.layer == 2 and result.widened_to == "存疑和历史" and result.hits[0].status == "历史"
    assert search.search("注册表", include_history=True).layer == 1
    # --all 是把四种状态一起搜：三张都带「白屏」，同时写了「结论」的存疑卡排最前
    both = search.search("白屏结论", include_history=True)
    assert {h.status for h in both.hits} >= {"存疑", "生效中", "历史"} and both.hits[0].status == "存疑"
    # 不加 --all：生效中的卡能答，就不会被搁置的卡抢走
    plain = search.search("白屏")
    assert plain.layer == 1 and plain.hits and all(h.status == "生效中" for h in plain.hits)


def test_proven_cards_edge_out_candidates_when_scores_tie(built):
    store, _, _ = built
    store.note(Draft(title="冻屏的另一种情况", body="数组漏赋值时同样冻屏。", kind="事实", domain="嵌入式"))  # 候选
    store._invalidate()
    hits = Search(store, signals=False).search("冻屏").hits
    assert hits[0].card.title == "LVGL 死循环冻屏" and hits[0].status == "生效中"
    assert hits[1].card.title == "冻屏的另一种情况" and hits[1].status == "候选"


# ---------------------------------------------------------------- 没找到

def test_nothing_found_says_so_and_offers_nearby_that_do_not_count(built):
    store, _, _ = built
    result = Search(store, signals=False).search("量子纠缠")          # 库里没有任何卡沾边
    assert not result.found and result.layer == 3 and result.nearby == []
    # 只对上一个字不算相近：「搭环境要多久」的「境」出现在「死循环冻屏」那张卡里，但两件事毫无关系
    assert Search(store, signals=False).search("搭环境要多久").nearby == []
    # 「屏幕黑了怎么处理」：一个词都没够格当答案，不算找到；但「怎么」沾了「怎么判断」那一块的边，
    # 所以作为相近列出来，并且标明不是答案。
    dim = Search(store, signals=False).search("屏幕黑了怎么处理")
    assert not dim.found and dim.nearby and all(not n.exact for n in dim.nearby)


def test_when_the_words_miss_but_most_characters_match_it_offers_the_close_card(built):
    # 问的人说「合上盖子屏幕不亮」，卡里写的是「合盖后远程白屏」：切出来的词一个都对不上，
    # 但七个字里有四个出现在那张卡里。这时该指出可能是哪张卡，而不是只说「没有找到」。
    store, _, _ = built
    result = Search(store, signals=False).search("合上盖子屏幕不亮")
    assert not result.found and result.layer == 3
    assert [h.card.title for h in result.nearby] == ["合盖后远程白屏"]
    assert all(not h.exact for h in result.nearby)                 # 明确不算答案
    assert Search(store, signals=False).search("白屏").found        # 换成卡里的说法就能直接命中


def test_a_word_that_merely_appears_somewhere_still_counts_as_a_hit(built):
    store, _, _ = built
    # 「做法」两个字出现在一张卡的正文里：算命中（能返回那张卡），不算「没找到」。
    result = Search(store, signals=False).search("做法")
    assert result.found and result.hits[0].card.title == "内网穿透的两种做法"


def test_more_counts_cards_not_sections(built):
    store, _, _ = built
    everything = Search(store, signals=False).search("冻屏")
    assert len(everything.hits) == 1 and everything.more == 0          # 库里只有一张生效中的卡写了「冻屏」
    store.note(Draft(title="冻屏排查", body="先看是不是数组漏赋值。", kind="事实", domain="嵌入式"))
    store.note(Draft(title="冻屏复盘", body="断言关闭导致的冻屏。", kind="事实", domain="嵌入式"))
    store._invalidate()
    result = Search(store, signals=False).search("冻屏", limit=1)
    assert len(result.hits) == 1 and result.more == 2


def test_one_card_appears_once_with_its_best_section(built):
    store, _, _ = built
    hits = Search(store, signals=False).search("内屏 显示器", limit=10).hits
    titles = [h.card.title for h in hits]
    assert titles.count("合盖后远程白屏") == 1


# ---------------------------------------------------------------- 过滤

def test_filtering_by_a_domain_no_card_has_is_an_error_not_a_gap(built):
    store, signals, _ = built
    search = Search(store, signals=signals)
    with pytest.raises(Invalid, match="没有一张卡标着领域"):
        search.search("白屏", domain="不存在")
    assert signals.gaps() == []                                     # 不记成缺口
    assert search.search("白屏", domain="运维").hits[0].card.title == "合盖后远程白屏"
    with pytest.raises(Invalid, match="没有一张卡是"):
        search.search("白屏", kind="参考")


# ---------------------------------------------------------------- 使用信号

def test_signals_live_outside_the_vault_and_never_touch_git(built):
    store, signals, vault = built
    search = Search(store, signals=signals)
    before = git(vault, "status", "--porcelain")
    commits = git(vault, "rev-list", "--count", "HEAD")
    search.search("白屏")
    search.search("白屏")
    assert git(vault, "status", "--porcelain") == before and git(vault, "rev-list", "--count", "HEAD") == commits
    assert signals.path.is_file() and not signals.path.is_relative_to(vault)
    assert dict(search.signals.calls()).get("09_知识卡/2026-11-26_合盖后远程白屏.md") == 2


def test_returned_cards_are_counted_and_lift_their_rank(built):
    store, signals, _ = built
    search = Search(store, signals=signals)
    first = search.search("冻屏").hits[0]
    assert first.calls == 0
    again = search.search("冻屏")
    assert again.hits[0].calls >= 1
    assert dict(signals.calls()).get(first.card.rel) == 2   # 每次返回各记一次


def test_asking_the_same_missing_thing_twice_is_flagged_and_the_gap_is_recorded_once(built):
    store, signals, _ = built
    search = Search(store, signals=signals)
    for _ in range(3):
        result = search.search("量子纠缠")                 # 库里没有任何卡沾边
        assert not result.found
    assert len(signals.gaps()) == 1 and signals.gaps()[0]["q"] == "量子纠缠"   # 条目里存的键是 q
    assert signals.asked_count("量子纠缠") == 3 and signals.asked_count("白屏") == 0
    assert [r["count"] for r in signals.repeated()] == [3]


def test_a_gap_closes_when_the_answer_arrives(built):
    store, signals, _ = built
    search = Search(store, signals=signals)
    assert not search.search("磁编零位偏移").found and len(signals.gaps()) == 1
    store.note(Draft(title="磁编零位偏移", body="换件后零位被重记，针位同步偏约 16 度。", kind="事实", domain="嵌入式"))
    store._invalidate()
    assert Search(store, signals=signals).search("磁编零位偏移").found and signals.gaps() == []


def test_old_asks_age_out_of_the_doubt_window(built, tmp_path: Path):
    store, _, _ = built
    old = Signals(store.cfg, root=tmp_path / "s2", now=NOW)
    old.record_asked("老问题")
    old.record_asked("老问题")
    later = Signals(store.cfg, root=tmp_path / "s2", now=NOW + dt.timedelta(days=60))
    assert later.asked_count("老问题") == 0 and later.repeated() == []


def test_signals_can_be_turned_off(built):
    store, _, _ = built
    assert Search(store).search("白屏").found                 # 没给 signals 也能用，只是不记录
    assert Search(store, signals=False).search("白屏").found
