"""MCP 接口的端到端测试：用 mcp 包自带的客户端，通过 stdio 协议连上 server 真跑。

不是只测函数：server 作为子进程启动，客户端走 initialize → call_tool 全流程。
vault 用临时目录，信号库也改到临时目录，不碰真实的 ~/.kb。
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from conftest import SRC, run


def server_params(vault: Path, signals_root: Path) -> StdioServerParameters:
    env = dict(os.environ)
    env.update({
        "KB_VAULT": str(vault),
        "KB_SIGNALS_DIR": str(signals_root),
        "KB_TODAY": "2026-11-26",
        "KB_CONFIG": str(vault.parent / "no-user-config.toml"),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONPATH": str(SRC),
    })
    return StdioServerParameters(command=sys.executable, args=["-m", "kb.mcp_server"], env=env)


async def with_session(vault: Path, signals_root: Path, body) -> None:
    params = server_params(vault, signals_root)
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            await body(session)


async def one_result(session, name: str, **arguments) -> dict:
    """调一个工具并解析 JSON 返回。加超时，卡死时快速失败。"""
    result = await asyncio.wait_for(session.call_tool(name, arguments=arguments), 30)
    assert not result.isError, result.content
    return json.loads(result.content[0].text)


def test_lists_exactly_the_seven_tools(vault, tmp_path: Path) -> None:
    async def scenario(session) -> None:
        tools = {tool.name for tool in (await session.list_tools()).tools}
        assert tools == {"search", "read", "note", "review", "status", "skills_promotable", "promote_skill"}

    asyncio.run(with_session(vault, tmp_path / "signals", scenario))


def test_search_and_note_over_mcp(vault, tmp_path: Path) -> None:
    """验收要求：通过协议真的完成一次检索和一次入库。"""
    # 先从命令行入口种一张卡，让检索有东西可找（命令行和 MCP 是同一个人的两个口）
    code, out, err = run(vault, "note", "合盖后远程白屏", "内屏被禁用后远程会话只剩白屏，把内屏启用即可恢复。",
                         "--kind", "事实", "--domain", "运维")
    assert code == 0, err

    async def scenario(session) -> None:
        found = await one_result(session, "search", question="合盖后远程白屏")
        assert found["found"] is True
        hit = found["hits"][0]
        assert hit["title"] == "合盖后远程白屏"
        assert hit["status"] == "候选"
        assert "内屏" in hit["text"]
        assert found["more"] == 0

        written = await one_result(session, "note", card={
            "title": "RustDesk 中继端口",
            "body": "自建中继默认监听 21116 端口，防火墙要放行。",
            "kind": "事实", "domain": "运维",
        })
        assert written["ok"] is True
        assert (vault / written["path"]).is_file()

        # note 直接成卡，收件箱应为空：review 的清单路径也走一遍
        pending = await one_result(session, "review")
        assert pending["pending"] == []

    asyncio.run(with_session(vault, tmp_path / "signals", scenario))

    # 入库确实落了盘，命令行这边也读得到：同一个库
    code, out, _ = run(vault, "search", "RustDesk 中继")
    assert code == 0
    assert "RustDesk 中继端口" in out


def test_blocked_note_returns_reason_not_exception(vault, tmp_path: Path) -> None:
    async def scenario(session) -> None:
        result = await asyncio.wait_for(session.call_tool("note", arguments={"card": {
            "title": "这是一个远远超过二十五个汉字上限的会把文体检查拦下来的标题",
            "body": "内容。", "kind": "事实", "domain": "运维",
        }}), 30)
        assert not result.isError          # 被拦是正常结果，不是异常
        data = json.loads(result.content[0].text)
        assert data["ok"] is False and data["written"] is False
        texts = json.dumps(data, ensure_ascii=False)
        assert "标题" in texts             # 拦住的原因在结果里

    asyncio.run(with_session(vault, tmp_path / "signals", scenario))


def test_read_and_status_over_mcp(vault, tmp_path: Path) -> None:
    run(vault, "note", "RustDesk 中继端口", "自建中继默认监听 21116 端口。\n\n## 相关\n\n- 无",
        "--kind", "事实", "--domain", "运维")

    async def scenario(session) -> None:
        read = await one_result(session, "read", card="RustDesk 中继端口")
        assert read["status"] == "候选"
        assert "21116" in read["text"]
        assert "相关" in read["sections"]

        status = await one_result(session, "status")
        assert status["counts"]["候选"] == 1

    asyncio.run(with_session(vault, tmp_path / "signals", scenario))
