"""做法卡晋升为技能：够格条件、生成 SKILL.md、promoted_to、git 提交，命令行和 MCP 两条路都走一遍。"""
from __future__ import annotations

import asyncio
import contextlib
import io
import json
import os
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from conftest import SRC, commit_count, git
from kb import cli, config
from kb.store import Draft, Invalid, Store

BODY = "内屏被禁用后，远程会话拿不到可渲染的显示器。先启用内屏再连远程。\n\n## 注意\n\n部分驱动禁用内屏会导致外接屏也黑屏。\n"
APPLIES = "Windows 合盖后走远程桌面"
SKILL_REL = "skills/合盖远程白屏的解法/SKILL.md"


def howto(title: str = "合盖远程白屏的解法", body: str = BODY, **kwargs) -> Draft:
    return Draft(title=title, body=body, kind="做法", domain="运维", applies_when=APPLIES, **kwargs)


def seed_eligible(store: Store, draft: Draft | None = None) -> str:
    """造一张够格的做法卡：转正 + 记满 3 次有效，返回卡的相对路径。"""
    result = store.note(draft or howto())
    store.transition(result.rel, "生效中")
    for _ in range(3):
        store.mark_valid(result.rel)
    return result.rel


def seeded_store(vault: Path) -> Store:
    return Store(config.load(vault))


def run(vault: Path | None, *args: str) -> tuple[int, str, str]:
    """从命令行入口走一遍，返回（退出码，标准输出，标准错误）。"""
    out, err = io.StringIO(), io.StringIO()
    argv = ["--vault", str(vault), *args] if vault is not None else list(args)
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


# ---------------------------------------------------------------- store

def test_unqualified_cards_are_not_listed(vault: Path):
    store = seeded_store(vault)
    # 不是做法卡：即使生效中、记满 3 次有效也不够格
    fact = store.note(Draft(title="中继端口", body="自建中继默认监听 21116 端口。", kind="事实", domain="运维"))
    store.transition(fact.rel, "生效中")
    for _ in range(3):
        store.mark_valid(fact.rel)
    # 做法卡但有效次数不足
    store.transition(store.note(howto(title="生效但只记过一次")).rel, "生效中")
    store.mark_valid("生效但只记过一次")
    # 做法卡但还在候选
    store.note(howto(title="还在候选的做法"))
    assert store.promotion_candidates() == []
    assert store.promotion_count() == 0


def test_qualified_card_is_listed_and_promoted(vault: Path):
    store = seeded_store(vault)
    rel = seed_eligible(store)
    before = commit_count(vault)
    assert [c.rel for c in store.promotion_candidates()] == [rel]

    result = store.promote_to_skill(rel)
    assert result.rel == SKILL_REL
    text = (vault / SKILL_REL).read_text(encoding="utf-8")
    # 内容全部来自这张卡：frontmatter 有 name 和「什么时候用」，正文有适用条件、步骤、已知坑
    assert "name: 合盖远程白屏的解法" in text
    assert f"description: 什么时候用：{APPLIES}" in text
    assert APPLIES in text
    assert "启用内屏再连远程" in text
    assert "### 注意" in text and "外接屏也黑屏" in text
    assert "[[2026-11-26_合盖远程白屏的解法]]" in text
    # 卡上有 promoted_to，恰好指向技能文件
    assert store.resolve(rel).meta["promoted_to"] == SKILL_REL
    # 有对应的 git 提交，工作区干净
    assert result.commit and commit_count(vault) == before + 1
    assert git(vault, "log", "-1", "--format=%s") == "把做法卡「合盖远程白屏的解法」晋升为技能"
    assert git(vault, "status", "--porcelain") == ""
    # 已晋升的不会再被列出
    assert store.promotion_candidates() == []


def test_promoting_twice_is_rejected(vault: Path):
    store = seeded_store(vault)
    rel = seed_eligible(store)
    store.promote_to_skill(rel)
    before = commit_count(vault)
    with pytest.raises(Invalid) as caught:
        store.promote_to_skill(rel)
    assert "已经晋升过" in str(caught.value)
    assert commit_count(vault) == before  # 第二次没有写入


def test_promotion_errors_say_what_is_missing(vault: Path):
    store = seeded_store(vault)
    fact = store.note(Draft(title="中继端口", body="自建中继默认监听 21116 端口。", kind="事实", domain="运维"))
    with pytest.raises(Invalid) as caught:
        store.promote_to_skill(fact.rel)
    message = str(caught.value)
    assert "只有「做法」卡" in message and "要「生效中」" in message and "不足 3 次" in message
    rel = store.note(howto()).rel
    store.transition(rel, "生效中")
    with pytest.raises(Invalid) as caught:
        store.promote_to_skill(rel)
    assert "不足 3 次" in str(caught.value)


def test_existing_skill_file_is_not_overwritten(vault: Path):
    store = seeded_store(vault)
    rel = seed_eligible(store)
    existing = vault / "skills" / "合盖远程白屏的解法" / "SKILL.md"
    existing.parent.mkdir(parents=True)
    existing.write_text("手写的技能", encoding="utf-8")
    with pytest.raises(Invalid) as caught:
        store.promote_to_skill(rel)
    assert "已经存在" in str(caught.value)
    assert existing.read_text(encoding="utf-8") == "手写的技能"


# ---------------------------------------------------------------- 命令行

def seed_via_cli(vault: Path) -> str:
    """从命令行入口造一张够格的做法卡，返回标题。"""
    assert run(vault, "note", "合盖远程白屏的解法", "先启用内屏再连远程。", "--kind", "做法",
               "--domain", "运维", "--applies-when", APPLIES)[0] == 0
    assert run(vault, "promote", "合盖远程白屏的解法")[0] == 0
    for _ in range(3):
        assert run(vault, "valid", "合盖远程白屏的解法")[0] == 0
    return "合盖远程白屏的解法"


def test_cli_lists_and_promotes(vault: Path):
    title = seed_via_cli(vault)
    before = commit_count(vault)
    code, out, err = run(vault, "skills")
    assert code == 0 and err == ""
    assert "够格晋升为技能的做法卡 1 张" in out and title in out
    code, out, _ = run(vault, "skills", "--json")
    assert code == 0 and json.loads(out)["candidates"][0]["title"] == title
    code, out, err = run(vault, "skill", title, "--json")
    assert code == 0 and err == ""
    data = json.loads(out)
    assert data["ok"] is True and data["path"] == SKILL_REL
    assert (vault / SKILL_REL).is_file()
    assert commit_count(vault) == before + 1
    # 晋升后不再列出，再次晋升被拒绝
    code, out, _ = run(vault, "skills")
    assert "没有够格晋升为技能的做法卡" in out
    code, _, err = run(vault, "skill", title)
    assert code == 1 and "已经晋升过" in err


def test_cli_rejects_unqualified_card_with_reason(vault: Path):
    assert run(vault, "note", "还在候选的做法", "先启用内屏再连远程。", "--kind", "做法",
               "--domain", "运维", "--applies-when", APPLIES)[0] == 0
    code, _, err = run(vault, "skill", "还在候选的做法")
    assert code == 1 and "要「生效中」" in err and "不足 3 次" in err


def test_status_mentions_promotion_count(vault: Path):
    seed_via_cli(vault)
    code, out, _ = run(vault, "status")
    assert code == 0 and "做法卡够格晋升为技能：1 张" in out
    seed_eligible(seeded_store(vault), howto(title="第二种解法"))
    code, out, _ = run(vault, "status", "--json")
    assert json.loads(out)["promotion_ready"] == 2


# ---------------------------------------------------------------- MCP

async def one_result(session: ClientSession, name: str, **arguments) -> dict:
    result = await asyncio.wait_for(session.call_tool(name, arguments=arguments), 30)
    assert not result.isError, result.content
    return json.loads(result.content[0].text)


def test_promotion_over_mcp(vault, tmp_path: Path):
    """验收要求：MCP 这条路也真的走一遍：列出够格的、执行晋升。"""
    store = seeded_store(vault)
    rel = seed_eligible(store)
    env = dict(os.environ)
    env.update({"KB_VAULT": str(vault), "KB_SIGNALS_DIR": str(tmp_path / "signals"),
                "KB_TODAY": "2026-11-26", "KB_CONFIG": str(vault.parent / "no-user-config.toml"),
                "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(SRC)})
    params = StdioServerParameters(command=sys.executable, args=["-m", "kb.mcp_server"], env=env)

    async def scenario(session: ClientSession) -> None:
        listed = await one_result(session, "skills_promotable")
        assert [c["path"] for c in listed["candidates"]] == [rel]
        done = await one_result(session, "promote_skill", card=rel)
        assert done["ok"] is True and done["path"] == SKILL_REL
        assert (vault / SKILL_REL).is_file()
        after = await one_result(session, "skills_promotable")
        assert after["candidates"] == []
        status = await one_result(session, "status")
        assert status["promotion_ready"] == 0

    async def main() -> None:
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                await scenario(session)

    asyncio.run(main())
