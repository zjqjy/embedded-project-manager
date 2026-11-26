"""主题总览卡与缺口清单：一个领域一张总览、检索时排在前面、status 里的提示、kb gaps。"""
from __future__ import annotations

from pathlib import Path

import pytest

from conftest import run
from kb import config
from kb.signals import Signals
from kb.store import Blocked, Draft, Invalid, Store

OPS = "运维"


@pytest.fixture
def ops_cards(vault: Path) -> Store:
    """运维领域五张卡：到了该做总览的数目。"""
    store = Store(config.load(vault))
    for title, body in (("远程白屏", "内屏被禁用后远程会话拿不到显示器。"),
                        ("内网穿透", "frp 隧道和 Tailscale 各适合一种场景。"),
                        ("服务自启", "Windows 服务要把启动类型改成自动。"),
                        ("端口被占", "两个进程同绑一个端口时，旧实例会吞掉请求。"),
                        ("日志位置", "服务日志默认在程序目录下。")):
        store.note(Draft(title=title, body=body, kind="事实", domain=OPS))
    return store


def note_overview(store: Store, title: str = "运维速览", body: str = "这五件事是运维上最常踩的坑，各自见下面的卡。", **fields):
    return store.note(Draft(title=title, body=body, kind="参考", domain=OPS, overview_for=True, **fields))


# ---------------------------------------------------------------- 一个领域一张总览

def test_overview_flag_means_my_own_domain(ops_cards: Store, vault: Path):
    result = note_overview(ops_cards)
    text = (vault / result.rel).read_text(encoding="utf-8")
    assert f"overview_for: {OPS}\n" in text                       # 没写领域名，自动取自己的领域


def test_an_overview_may_not_summarise_a_different_domain(ops_cards: Store):
    with pytest.raises(Blocked) as caught:
        ops_cards.note(Draft(title="串了领域的总览", body="内容。", kind="参考", domain=OPS, overview_for="嵌入式"))
    assert any("两者要一致" in e for _, reports in caught.value.items for r in reports for e in r.errors)


def test_only_one_overview_per_domain_but_it_can_be_updated_or_replaced(ops_cards: Store):
    first = note_overview(ops_cards)
    with pytest.raises(Blocked) as caught:
        note_overview(ops_cards, title="第二张运维总览")
    assert any("已经有一张总览了" in e and "--update" in e and "--supersede" in e
               for _, reports in caught.value.items for r in reports for e in r.errors)
    # 更新那张总览本身不算重复
    ops_cards.update(first.rel, Draft(body="\n再补一句。", kind="参考", domain=OPS))
    assert ops_cards.resolve(first.rel).meta["overview_for"] == OPS           # 标记没丢
    # 重写：新的取代旧的，旧的成为历史
    second = ops_cards.supersede(first.rel, Draft(title="运维速览（新版）", body="重新归纳过的内容。", kind="参考", domain=OPS, overview_for=True))
    assert ops_cards.resolve(second.rel).meta["overview_for"] == OPS
    assert ops_cards.status_of(ops_cards.resolve(first.rel)) == "历史"
    # 历史的总览不占名额
    third = ops_cards.supersede(second.rel, Draft(title="运维速览（再版）", body="又一次归纳。", kind="参考", domain=OPS, overview_for=True))
    assert ops_cards.resolve(third.rel).meta["overview_for"] == OPS


def test_archiving_the_overview_frees_the_slot(ops_cards: Store):
    first = note_overview(ops_cards)
    ops_cards.archive(first.rel) if hasattr(ops_cards, "archive") else ops_cards.transition(first.rel, "历史")
    assert note_overview(ops_cards, title="重新做的运维总览").rel.endswith("重新做的运维总览.md")


# ---------------------------------------------------------------- 检索时总览排前面

OVERVIEW_BODY = "运维上最常踩的坑：显示器、隧道、启动类型、端口、日志。"


def test_overview_ranks_first_when_it_matches_as_well_as_the_specific_card(ops_cards: Store):
    from kb.search import Search
    note_overview(ops_cards, body=OVERVIEW_BODY)
    # 「启动类型」在总览和具体那张卡的正文里各出现一次：分数相同，总览靠加分排在前面。
    hits = Search(ops_cards, signals=False).search("启动类型").hits
    assert [h.card.title for h in hits][:2] == ["运维速览", "服务自启"]
    assert hits[0].card.meta.get("overview_for") == OPS and hits[0].score == hits[1].score


def test_overview_does_not_outrank_a_card_that_matches_far_better(ops_cards: Store):
    from kb.search import Search
    note_overview(ops_cards, body=OVERVIEW_BODY)
    # 具体的卡匹配得好得多时，它排在前面：总览的加分只是同分时的决胜，不能压过内容本身
    hits = Search(ops_cards, signals=False).search("显示器拿不到").hits
    assert hits[0].card.title == "远程白屏" and hits[0].score > hits[1].score


# ---------------------------------------------------------------- 命令行

def test_cli_overview_switch_and_json_field(vault: Path):
    import json
    store = Store(config.load(vault))
    store.note(Draft(title="内网穿透", body="frp 隧道和 Tailscale。", kind="事实", domain=OPS))
    path = vault.parent / "overview.json"
    path.write_text(json.dumps({"title": "运维速览", "body": "归纳。", "kind": "参考", "domain": OPS, "overview": True}, ensure_ascii=False), encoding="utf-8")
    code, out, err = run(vault, "note", "--in", str(path))
    assert code == 0, err
    assert "overview_for: 运维" in (vault / "09_知识卡" / "2026-11-26_运维速览.md").read_text(encoding="utf-8")
    code, out, err = run(vault, "note", "第二张", "归纳。", "--kind", "参考", "--domain", OPS, "--overview")
    assert code == 2 and "已经有一张总览了" in out and "--update" in out
    code, out, _ = run(vault, "search", "内网穿透")
    assert "[候选 · 总览 · 参考 · 运维]" in out or "总览" not in out      # 命中总览时会标出来
    code, out, _ = run(vault, "search", "归纳")
    assert "总览" in out


def test_cli_status_says_which_domains_need_an_overview(ops_cards: Store, vault: Path):
    out = run(vault, "status")[1]
    assert "卡多到该做一张总览的领域" in out and OPS in out and "kb propose --overview" in out
    assert "已有总览的领域" not in out
    note_overview(ops_cards)
    out = run(vault, "status")[1]
    assert f"已有总览的领域：{OPS}" in out and "该做一张总览" not in out


def test_cli_gaps_lists_and_resolves(vault: Path):
    code, out, _ = run(vault, "gaps")
    assert code == 0 and "缺口清单是空的" in out
    run(vault, "search", "量子纠缠")
    run(vault, "search", "暗物质")
    code, out, _ = run(vault, "gaps")
    assert code == 0 and "共 2 个" in out and "量子纠缠" in out and "暗物质" in out
    assert out.index("暗物质") < out.index("量子纠缠")                # 新的在前
    code, out, _ = run(vault, "gaps", "--limit", "1")
    assert "暗物质" in out and "量子纠缠" not in out and "只列出前几个" in out
    code, out, _ = run(vault, "gaps", "--resolve", "暗物质")
    assert code == 0 and "已从缺口清单里划掉" in out
    assert "暗物质" not in run(vault, "gaps")[1] and "量子纠缠" in run(vault, "gaps")[1]
    assert run(vault, "gaps", "--resolve", "本来就没有的")[1].count("本来就不在清单里") == 1
    assert Signals(config.load(vault)).gaps() and Signals(config.load(vault)).gaps()[0]["q"] == "量子纠缠"
