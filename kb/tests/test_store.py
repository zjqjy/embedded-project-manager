"""状态机：每次写入、每次状态变化都落到文件并提交一次；不合法的操作不留痕迹。"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from conftest import commit_count, git, make_pdf
from kb import config
from kb.store import Blocked, Draft, Flags, Invalid, Store

TODAY = dt.date(2026, 11, 26)
LONG_TITLE = "笔记本合盖后 RustDesk 远程白屏：内屏被禁用，用 RustDesk 虚拟显示器或 HDMI 诱骗器解决"
BODY = "内屏被禁用后，远程会话拿不到可渲染的显示器。\n\n## 怎么判断\n\n设备管理器里内屏显示已禁用。\n"


@pytest.fixture
def store(vault: Path) -> Store:
    return Store(config.load(vault), today=TODAY)


def draft(title: str = "合盖后远程白屏", body: str = BODY, **kwargs) -> Draft:
    return Draft(title=title, body=body, kind=kwargs.pop("kind", "事实"), domain=kwargs.pop("domain", "运维"), **kwargs)


def put(vault: Path, rel: str, text: str) -> Path:
    path = vault / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    git(vault, "add", "-A")
    git(vault, "commit", "-q", "-m", "seed " + rel)
    return path


def status_of(store: Store, ref: str) -> str:
    return store.status_of(store.resolve(ref))


def test_note_writes_a_candidate_and_commits_once(store: Store, vault: Path):
    before = commit_count(vault)
    result = store.note(draft(tags=["rustdesk"], origin={"project": "em", "step": "S23-B"}))
    assert result.rel == "09_知识卡/2026-11-26_合盖后远程白屏.md"
    assert commit_count(vault) == before + 1 and result.commit
    text = (vault / result.rel).read_text(encoding="utf-8")
    assert text.startswith("---\naliases: [合盖后远程白屏]\nkind: 事实\ndomain: 运维\nstatus: 候选\n")
    assert "source: 人工\n" in text and "origin: {project: em, step: S23-B}\n" in text
    assert "\n# 合盖后远程白屏\n\n" + BODY in text
    assert git(vault, "log", "-1", "--format=%s") == "新增知识卡「合盖后远程白屏」"
    assert git(vault, "status", "--porcelain") == ""  # 没有遗漏的未提交改动
    assert store.counts() == {"生效中": 0, "候选": 1, "存疑": 0, "历史": 0, "提议": 0}


def test_same_title_gets_a_new_file_instead_of_overwriting(store: Store):
    store.note(draft())
    second = store.note(draft(), Flags(new=True))
    assert second.rel == "09_知识卡/2026-11-26_合盖后远程白屏-2.md"


@pytest.mark.parametrize("bad, rule", [
    (draft(title=LONG_TITLE), "文体"),
    (draft(body=BODY + "\n服务器在 203.0.113.10。"), "敏感"),
    (draft(kind=None), "格式"),
    (draft(kind="做法", applies_when=None), "格式"),
])
def test_blocked_writes_nothing(store: Store, vault: Path, bad, rule):
    before = commit_count(vault)
    with pytest.raises(Blocked) as caught:
        store.note(bad)
    assert rule in [rep.name for pair in caught.value.items for rep in pair[1] if not rep.ok]
    assert commit_count(vault) == before and not store.cards()
    assert git(vault, "status", "--porcelain") == ""


def test_sensitive_passes_only_when_acknowledged_and_is_flagged(store: Store, vault: Path):
    risky = draft(body=BODY + "\n服务器在 203.0.113.10。")
    with pytest.raises(Blocked):
        store.note(risky)
    result = store.note(risky, Flags(sensitive=True))
    assert "sensitive: true" in (vault / result.rel).read_text(encoding="utf-8")


def test_duplicate_blocks_until_you_choose_what_it_is(store: Store, vault: Path):
    put(vault, "30_方法论/old.md", f"---\ntype: 快捕\nstatus: 沉淀\n---\n# {LONG_TITLE}\n\n旧内容。\n")
    with pytest.raises(Blocked) as caught:
        store.note(draft())
    message = " ".join(e for pair in caught.value.items for rep in pair[1] for e in rep.errors)
    assert "old.md" in message and "--update" in message and "--supersede" in message and "--new" in message
    assert store.note(draft(), Flags(new=True)).rel.endswith("合盖后远程白屏.md")
    assert len(store.cards()) == 2


def test_howto_card_requires_and_keeps_applicability(store: Store, vault: Path):
    with pytest.raises(Blocked):
        store.note(draft(title="远程白屏的处理办法", kind="做法", applies_when=None))
    result = store.note(draft(title="远程白屏的处理办法", kind="做法", applies_when="Windows 合盖后走远程桌面"))
    assert "applies_when: Windows 合盖后走远程桌面\n" in (vault / result.rel).read_text(encoding="utf-8")


def test_update_appends_and_upgrades_a_legacy_note(store: Store, vault: Path):
    put(vault, "30_方法论/note.md", f"---\ntype: 快捕\nstatus: 沉淀\ntags: [a]\n---\n# {LONG_TITLE}\n\n原文第一段。\n")
    before = commit_count(vault)
    result = store.update("note.md", Draft(body="补充的新结论。", kind="事实", domain="运维", tags=["b"]))
    assert commit_count(vault) == before + 1
    text = (vault / "30_方法论/note.md").read_text(encoding="utf-8")
    assert "status: 生效中\n" in text and "kind: 事实\n" in text and "domain: 运维\n" and "tags: [a, b]\n" in text
    assert "原文第一段。" in text and "## 补充（2026-11-26）\n\n补充的新结论。" in text
    assert text.count(f"# {LONG_TITLE}") == 1  # 原标题不动；它的文体问题只提示不拦
    assert git(vault, "log", "-1", "--format=%s") == f"更新「{LONG_TITLE}」"
    assert result.reports[1].name == "文体" and result.reports[1].ok and result.reports[1].warnings


def test_update_can_replace_the_body(store: Store, vault: Path):
    put(vault, "30_方法论/note.md", "---\nstatus: 沉淀\n---\n# 原来的内容\n\n旧正文。\n")
    store.update("note.md", Draft(body="全新的正文。", kind="事实", domain="运维"), Flags(replace=True))
    text = (vault / "30_方法论/note.md").read_text(encoding="utf-8")
    assert "全新的正文。" in text and "旧正文。" not in text and text.count("# ") == 1


def test_archived_cards_must_be_rewritten_not_updated(store: Store, vault: Path):
    put(vault, "08_快捕/2026-10-31_old.md", f"---\ntype: 快捕\nstatus: 历史\n---\n# {LONG_TITLE}\n\n旧卡内容。\n")
    OLD = "2026-10-31_old.md"
    assert status_of(store, OLD) == "历史"  # 明确归档过的才是历史
    with pytest.raises(Invalid, match="--supersede"):
        store.update(OLD, draft())
    before = commit_count(vault)
    result = store.supersede(OLD, draft())
    assert commit_count(vault) == before + 1  # 新卡和旧卡的改动在同一次提交里
    new = (vault / result.rel).read_text(encoding="utf-8")
    assert "status: 候选\n" in new and "source: 旧卡重写\n" in new and "replaces: 08_快捕/2026-10-31_old.md\n" in new
    old = (vault / "08_快捕/2026-10-31_old.md").read_text(encoding="utf-8")
    # 值里有方括号，前言模块会给它加引号
    assert "status: 历史\n" in old and 'superseded_by: "[[2026-11-26_合盖后远程白屏]]"\n' in old and "旧卡内容。" in old
    assert git(vault, "log", "-1", "--format=%s").startswith("把「")


def test_old_capture_cards_are_candidates_and_can_be_updated(store: Store, vault: Path):
    # 旧快捕卡里很多是还在用的知识，按候选对待：默认能搜到，也能直接补充内容
    put(vault, "08_快捕/2026-10-31_old.md", f"---\ntype: 快捕\nstatus: 快捕\n---\n# {LONG_TITLE}\n\n旧卡内容。\n")
    OLD = "2026-10-31_old.md"
    assert status_of(store, OLD) == "候选"
    result = store.update(OLD, Draft(body="补充的新结论。", kind="事实", domain="运维"))
    text = (vault / "08_快捕/2026-10-31_old.md").read_text(encoding="utf-8")
    assert "status: 候选\n" in text and "## 补充（2026-11-26）" in text and "旧卡内容。" in text
    assert result.commit
    # 重写它之后，它才成为历史
    store.supersede(OLD, draft())
    assert status_of(store, OLD) == "历史"


def test_proposals_wait_in_the_inbox_then_are_accepted_in_one_commit(store: Store, vault: Path):
    put(vault, "30_方法论/other.md", "---\nstatus: 沉淀\n---\n# 完全无关的卡\n\n内容。\n")
    before = commit_count(vault)
    first = store.propose(draft(body=BODY + "\n第一条。"))
    second = store.propose(draft(title="内网穿透的两种做法", body="frp 隧道和 Tailscale 各适合一种场景。"))
    third = store.propose(draft(title="断供的排查顺序", body="先看花费帽，再看账号是否被摘牌。"))
    assert commit_count(vault) == before + 3  # 每条提议一次提交
    assert first.rel.startswith(".kb/inbox/p-20261126-") and len(store.pending()) == 3
    assert status_of(store, first.rel) == "提议"
    assert store.counts()["提议"] == 3 and len(store.cards()) == 1  # 提议不算卡片

    results, commit = store.review_accept([Path(first.rel).stem, Path(second.rel).stem])
    assert commit_count(vault) == before + 4 and commit  # 收下两条，只提交一次
    assert all(r.commit == commit for r in results) and len(store.pending()) == 1
    for result in results:
        text = (vault / result.rel).read_text(encoding="utf-8")
        assert result.rel.startswith("09_知识卡/") and "status: 候选\n" in text and "source: AI提议\n" in text
    assert not (vault / first.rel).exists()
    assert git(vault, "log", "-1", "--format=%s") == "收下 2 条提议：「合盖后远程白屏」「内网穿透的两种做法」"

    assert store.review_reject([Path(third.rel).stem]) and commit_count(vault) == before + 5
    assert store.pending() == [] and len(store.cards()) == 3
    assert git(vault, "log", "-1", "--format=%s") == "丢弃提议：「断供的排查顺序」"


def test_accepting_a_batch_with_one_bad_proposal_moves_nothing(store: Store, vault: Path):
    first = store.propose(draft(title="第一条提议", body="内容足够。"))
    second = store.propose(draft(title="第二条提议", body="也没什么问题。"))
    # 提议之后，库里出现了一张和「第一条提议」重名的卡：收入时查重会拦住它
    put(vault, "30_方法论/same.md", "---\nstatus: 沉淀\n---\n# 第一条提议\n\n和某条提议重名。\n")
    before = commit_count(vault)
    with pytest.raises(Blocked) as caught:
        store.review_accept([Path(first.rel).stem, Path(second.rel).stem])
    assert [label for label, _ in caught.value.items] == [Path(first.rel).stem]
    assert commit_count(vault) == before, "一条不合格，整批都不该提交"
    assert len(store.pending()) == 2 and not any(c.rel.startswith("09_") for c in store.cards())
    # 说明它是另一件事之后，两条一起收入
    _, commit = store.review_accept([Path(first.rel).stem, Path(second.rel).stem], Flags(new=True))
    assert commit and len(store.pending()) == 0 and len([c for c in store.cards() if c.rel.startswith("09_")]) == 2


def test_sensitive_flag_applies_to_the_whole_batch(store: Store):
    first = store.propose(draft(title="普通的一条", body="内容足够。"))
    risky = store.propose(draft(title="含地址的一条", body="服务器在 203.0.113.10。"), Flags(sensitive=True))
    _, commit = store.review_accept([Path(first.rel).stem, Path(risky.rel).stem], Flags(sensitive=True))
    assert commit
    flagged = {c.title: c.meta.get("sensitive") for c in store.cards() if c.rel.startswith("09_")}
    # --sensitive 是整批生效：同一批里不含敏感内容的卡也会被标上。只标一条就分两次收。
    assert flagged == {"普通的一条": True, "含地址的一条": True}


def test_accept_can_rewrite_the_history_card_it_duplicates(store: Store, vault: Path):
    put(vault, "08_快捕/old.md", f"---\ntype: 快捕\nstatus: 快捕\n---\n# {LONG_TITLE}\n\n旧卡内容。\n")
    proposal = store.propose(draft())  # 提议时查重只提示，不拦
    assert any("疑似和现有卡重复" in w for rep in proposal.reports for w in rep.warnings)
    with pytest.raises(Blocked):  # 收入时查重会拦
        store.review_accept([Path(proposal.rel).stem])
    _, commit = store.review_accept([Path(proposal.rel).stem], Flags(supersede="old.md"))
    assert commit and "status: 历史" in (vault / "08_快捕/old.md").read_text(encoding="utf-8")


def test_transitions_each_commit_and_reject_illegal_jumps(store: Store, vault: Path):
    created = store.note(draft())
    ref = created.rel
    before = commit_count(vault)
    assert store.transition(ref, "生效中").commit and status_of(store, ref) == "生效中"
    store.transition(ref, "存疑")
    assert store.resolve(ref).meta["previous"] == "生效中" and store.restore_target(ref) == "生效中"
    store.transition(ref, "生效中")
    assert "previous" not in store.resolve(ref).meta
    store.transition(ref, "存疑")
    store.transition(ref, "历史")
    assert commit_count(vault) == before + 5
    title = draft().title
    assert git(vault, "log", "--format=%s", "-5").splitlines() == [  # 从新到旧
        f"把「{title}」归档为历史",
        f"把「{title}」标记为存疑",
        f"把「{title}」恢复为生效中",
        f"把「{title}」标记为存疑",
        f"把「{title}」转为生效中",
    ]
    for bad in ("生效中", "存疑"):
        with pytest.raises(Invalid):
            store.transition(ref, bad)  # 历史卡不能直接回到生效中或存疑
    assert commit_count(vault) == before + 5
    with pytest.raises(Invalid, match="提议"):
        store.transition(store.propose(draft(title="一条提议", body="内容足够长。")).rel, "候选")


def test_promotion_refuses_a_bad_title(store: Store, vault: Path):
    ref = store.note(draft()).rel
    path = vault / ref
    path.write_text(path.read_text(encoding="utf-8").replace("# 合盖后远程白屏", f"# {LONG_TITLE}"), encoding="utf-8")
    with pytest.raises(Blocked):
        store.transition(ref, "生效中")
    assert status_of(store, ref) == "候选"


def test_mark_valid_counts(store: Store, vault: Path):
    ref = store.note(draft()).rel
    before = commit_count(vault)
    store.mark_valid(ref)
    result = store.mark_valid(ref, {"project": "em", "step": "S23-C"})
    assert commit_count(vault) == before + 2
    meta = store.resolve(ref).meta
    assert meta["valid_count"] == 2 and meta["last_valid"] == "2026-11-26" and meta["valid_origin"] == {"project": "em", "step": "S23-C"}
    assert git(vault, "log", "-1", "--format=%s") == "「合盖后远程白屏」记一次有效"


def test_works_without_git(tmp_path: Path):
    plain = tmp_path / "plain"
    plain.mkdir()
    config.init(plain, index_dirs=["09_知识卡", "08_快捕"])
    store = Store(config.load(plain), today=TODAY)
    result = store.note(draft())
    assert result.commit is None and (plain / result.rel).is_file()


def test_resolve_by_many_kinds_of_reference_and_ambiguity(store: Store):
    store.note(draft())
    store.note(draft(title="内网穿透", body="frp 和 Tailscale。"))
    wanted = "09_知识卡/2026-11-26_合盖后远程白屏.md"
    for ref in (wanted, "2026-11-26_合盖后远程白屏.md", "2026-11-26_合盖后远程白屏", "合盖后远程白屏"):
        assert store.resolve(ref).rel == wanted
    assert store.resolve("内网穿透").rel == "09_知识卡/2026-11-26_内网穿透.md"
    with pytest.raises(Invalid, match="找不到"):
        store.resolve("不存在的卡")
    put(store.vault, "30_方法论/another.md", "---\nstatus: 沉淀\n---\n# 内网穿透\n\n重复的标题。\n")
    # 文件名优先于标题：another.md 是唯一的文件名，直接命中，不受标题重名影响
    assert store.resolve("another.md").rel == "30_方法论/another.md"
    assert store.resolve("2026-11-26_内网穿透").rel == "09_知识卡/2026-11-26_内网穿透.md"
    assert store.resolve("30_方法论/another.md").title == "内网穿透"


def test_related_links_resolve_to_real_filenames(store: Store, vault: Path):
    store.note(draft())
    result = store.note(draft(title="远程白屏的排查顺序", body="先确认内屏状态。", related=["合盖后远程白屏", "不存在的卡"]))
    body = (vault / result.rel).read_text(encoding="utf-8")
    assert "- [[2026-11-26_合盖后远程白屏]]\n" in body and "- 不存在的卡（没找到同名卡，待补链）\n" in body


def test_attachments_are_checked_against_the_card_directory(store: Store, vault: Path):
    make_pdf(vault / "09_知识卡" / "assets" / "scanned.pdf")
    with pytest.raises(Blocked):
        store.note(draft(title="芯片手册速查", body="见 [手册](assets/scanned.pdf)。"))
    result = store.note(draft(title="芯片手册速查", body="见 [手册](assets/elsewhere.pdf)。"))
    assert any("可能尚未同步" in w for rep in result.reports for w in rep.warnings)  # 找不到只提示


def test_preview_writes_nothing(store: Store, vault: Path):
    before = commit_count(vault)
    target, reports = store.preview(draft(title=LONG_TITLE), None, proposal=False)
    assert "候选卡" in target and any(not rep.ok for rep in reports) and commit_count(vault) == before
    with pytest.raises(Invalid, match="找不到"):  # 预览找不到要更新的卡，当然要报错
        store.preview(draft(), Flags(update="missing.md"), proposal=False)
    store.note(draft())
    target, reports = store.preview(Draft(body="补充一句。", kind="事实", domain="运维"), Flags(update="合盖后远程白屏"), proposal=False)
    assert target.startswith("更新 09_知识卡/2026-11-26_合盖后远程白屏.md（追加一段）") and all(rep.ok for rep in reports)
