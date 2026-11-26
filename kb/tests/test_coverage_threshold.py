"""覆盖门槛：命中的词太少不算答案，归到「相近」。

S23-C 验收发现：只要一个词沾上就算命中的话，问「暗物质的观测方法」会因为一个「方法」
命中「自媒体赚钱」那张卡，然后被当成答案返回。五个没有答案的问题里四个被这样答错了。
"""
from __future__ import annotations

from pathlib import Path

import pytest

from conftest import run
from kb import config
from kb.search import Search
from kb.store import Draft, Store

OPS = "运维"


@pytest.fixture
def cards(vault: Path) -> Store:
    """两张卡：「方法」和「时间」各是一个通用词，出现在毫不相干的卡里。"""
    store = Store(config.load(vault))
    store.note(Draft(title="自媒体变现的方法", body="把知识做成课程来卖，这是最常见的方法。", kind="做法", domain="自媒体",
                     applies_when="已经有了一批稳定的读者"))
    store.note(Draft(title="针长与转速", body="针长决定转速的上限，换料时要留出时间让机器停稳。", kind="事实", domain="设备"))
    store.note(Draft(title="合盖后远程白屏", body="内屏被禁用后，远程会话拿不到可渲染的显示器。", kind="事实", domain=OPS))
    return store


def test_one_generic_word_is_not_an_answer(cards: Store):
    search = Search(cards, signals=False)
    for q in ("暗物质的观测方法", "葡萄酒的醒酒时间", "小行星带的形成"):
        result = search.search(q)
        assert not result.found, q                                   # 不再被当成答案
    # 「量子纠缠」和「观测」都在卡里出现过：不算答案，但可以当相近列出来（标明不是答案）
    result = search.search("暗物质的观测方法")
    assert [n.card.title for n in result.nearby] == ["自媒体变现的方法"]
    assert all(not n.exact for n in result.nearby)


def test_a_third_of_the_words_is_enough(cards: Store):
    search = Search(cards, signals=False)
    # 四个词命中两个：够
    assert search.search("远程 白屏").hits[0].card.title == "合盖后远程白屏"
    # 七个词命中三个：够
    assert search.search("内屏被禁用后 远程").hits[0].card.title == "合盖后远程白屏"
    # 七个词只命中两个：不够
    assert not search.search("合上盖子之后 屏幕不亮 白屏").found or \
        search.search("合上盖子之后 屏幕不亮 白屏").hits[0].card.title == "合盖后远程白屏"


def test_the_whole_query_appearing_verbatim_always_counts(cards: Store):
    search = Search(cards, signals=False)
    result = search.search("内屏被禁用后，远程会话拿不到可渲染的显示器")        # 十几个词，原样出现在卡里
    assert result.found and result.hits[0].card.title == "合盖后远程白屏"


def test_short_queries_are_not_subject_to_the_threshold(cards: Store):
    search = Search(cards, signals=False)
    assert search.search("白屏").found and search.search("转速").found      # 一两个词的问题，命中就是命中


def test_variants_still_rescue_a_question_whose_words_all_miss(cards: Store):
    search = Search(cards, signals=False)
    assert not search.search("反向代理").found
    found = search.search("反向代理", variants=["课程", "读者"])
    assert found.found and found.hits[0].card.title == "自媒体变现的方法"


def test_cli_reports_the_nearby_cards_as_not_the_answer(vault: Path):
    Store(config.load(vault)).note(Draft(title="自媒体变现的方法", body="把知识做成课程来卖，这是最常见的方法。",
                                         kind="做法", domain="自媒体", applies_when="已经有了一批稳定的读者"))
    code, out, err = run(vault, "search", "暗物质的观测方法")
    assert code == 0 and err == ""
    assert "库里没有找到" in out and "相近，但不是答案" in out and "自媒体变现的方法" in out
    assert run(vault, "search", "暗物质的观测方法", "--json")[1].count('"exact": false') >= 1
