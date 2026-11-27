"""MCP 入口：把知识库核心暴露成 MCP 工具，给 AI 调用方用（stdio 传输）。

和命令行是同一个程序的两个人口：工具内部直接调 store、search，不复制命令行的逻辑。
找 vault 的方式：环境变量 KB_VAULT 优先，其次 config.find_vault()。
"""
from __future__ import annotations

import json
import os

from mcp.server.fastmcp import FastMCP

from . import config
from .search import Search, chunks_of
from .signals import Signals
from .store import Blocked, Draft, Flags, Invalid, Store

mcp = FastMCP("kb", instructions=(
    "本机的知识库：Markdown 卡片的检索、阅读与入库。"
    "先用 search 搜；结果里已经带了能用的内容，不要再读整张卡；"
    "状态是「候选」的卡标明尚未转正，内容可以用，但还没被验证过。"
    "搜不到时，把问题里的说法换成卡里可能用的词（产品名、报错原文、英文术语）再用 variants 搜一次。"
))


# ---------------------------------------------------------------- 工具

def _open_store() -> Store:
    vault = os.environ.get(config.VAULT_ENV) or config.find_vault()
    if vault is None:
        raise Invalid("找不到 vault：设置环境变量 KB_VAULT，或先运行 kb init")
    cfg = config.load(vault)
    if not cfg.initialized:
        raise Invalid(f"{vault} 还没初始化，先运行：kb init --vault \"{vault}\"")
    return Store(cfg)


def _payload(data: dict) -> str:
    """工具的返回值统一是 JSON 文本：调用方按字段读，不依赖排版。"""
    return json.dumps(data, ensure_ascii=False, indent=1)


@mcp.tool()
def search(question: str, limit: int = 5, variants: list[str] | None = None,
           domain: str | None = None) -> str:
    """检索知识库，回答「库里有没有关于 X 的知识」。默认第一个该用的工具。

    返回每条命中的标题、状态、小节名、小节正文。结果里已经带了能用的内容，
    不要再读整张卡；状态「候选」的卡尚未转正，内容可用但还没被验证。
    没找到时会列出相近的卡（标明不是答案）。搜不到时，把说法换成卡里可能用的词
    （产品名、报错原文、英文术语）放进 variants 再搜一次。

    参数：question 是问题或关键词；limit 最多返回几条（默认 5）；
    variants 是同义词/英文术语列表；domain 只在这个领域里找。
    """
    store = _open_store()
    result = Search(store, signals=Signals(store.cfg)).search(
        question, domain=domain, limit=limit, variants=[v for v in (variants or []) if v.strip()])
    data = {"query": question, "found": result.found, "layer": result.layer,
            "widened_to": result.widened_to, "more": result.more,
            "hits": [h.as_dict() for h in result.hits],
            "nearby": [h.as_dict() for h in result.nearby]}
    if not result.found:
        data["advice"] = "库里没有找到。换说法（variants 加同义词或英文术语）再搜一次，或者用 note 把答案记进来。"
    return _payload(data)


@mcp.tool()
def read(card: str, section: str | None = None, full: bool = False) -> str:
    """读一张卡的正文。search 给的小节不够用时才用；默认只读开头，和 kb read 一致。

    参数：card 是卡的路径、文件名或标题；section 只读这一节（小节名，可只写一部分）；
    full 读整张卡（含前言），和 section 只能用一个。
    """
    store = _open_store()
    target = store.resolve(card)
    chunks = chunks_of(target)
    if full and section:
        raise Invalid("full 和 section 只能用一个")
    if full:
        chosen, others = None, []
    elif section:
        wanted = section.strip().lower()
        chosen = next((c for c in chunks if c.heading.lower() == wanted), None) or \
            next((c for c in chunks if wanted in c.heading.lower()), None)
        if chosen is None:
            names = "、".join(c.heading for c in chunks if c.heading) or "（没有小节）"
            raise Invalid(f"「{target.title}」没有叫「{section}」的小节。它有：{names}")
        others = [c.heading for c in chunks[1:] if c.heading]
    else:
        chosen = chunks[0]
        others = [c.heading for c in chunks[1:] if c.heading]
    status = store.status_of(target)
    data = {"path": target.rel, "title": target.title, "status": status, "sections": others}
    if full:
        data["text"] = target.render()
    else:
        data["heading"] = chosen.heading
        data["text"] = chosen.text.rstrip()
    return _payload(data)


_NOTE_FIELDS = ("title", "body", "kind", "domain", "tags", "source", "origin",
                "applies_when", "overview", "sensitive", "related")


@mcp.tool()
def note(card: dict) -> str:
    """记一张卡：把一条知识写进库里，成为候选卡。搜完发现库里缺这个答案时用。

    参数 card 是一个 JSON 对象，字段和 kb note --in 的格式一致：
    title（必填，只写对象，结论放进正文第一行）、body（必填）、kind（事实/做法/案例/参考）、
    domain（必填）、tags、source、origin、applies_when（做法卡必填）、overview、sensitive、related。
    另外支持这些放行选项（对应命令行的 --update/--supersede/--new/--replace/--sensitive）：
    update=已有卡的引用（追加更新那张卡）、supersede=旧卡引用（重写成新卡）、
    new=true（确认和相似的卡是两件事）、replace=true（配合 update：整体替换正文）。
    被检查拦住时不抛异常，结果里 blocked 字段带着没通过的原因，照着改就行。
    """
    store = _open_store()
    unknown = sorted(set(card) - set(_NOTE_FIELDS) - {"update", "supersede", "new", "replace"})
    if unknown:
        raise Invalid("不认识的字段：" + "、".join(unknown) + "。能用的字段：" + "、".join(_NOTE_FIELDS))
    draft = Draft(
        title=str(card.get("title") or ""),
        body=str(card.get("body") or ""),
        kind=card.get("kind"),
        domain=card.get("domain"),
        tags=[str(t) for t in card.get("tags") or []],
        source=str(card.get("source") or "对话快捕"),
        origin=dict(card.get("origin") or {}),
        applies_when=card.get("applies_when"),
        overview_for=card.get("overview") or None,
        sensitive=bool(card.get("sensitive")),
        related=[str(r) for r in card.get("related") or []],
    )
    flags = Flags(sensitive=bool(card.get("sensitive")), update=card.get("update"),
                  supersede=card.get("supersede"), new=bool(card.get("new")),
                  replace=bool(card.get("replace")))
    try:
        result = store.note(draft, flags)
    except Blocked as exc:
        return _payload({"ok": False, "written": False,
                         "blocked": [{"item": label, "reports": [r.as_dict() for r in reports]}
                                     for label, reports in exc.items]})
    return _payload({"ok": True, **result.as_dict()})


@mcp.tool()
def review(accept: str | None = None, reject: str | None = None) -> str:
    """看待确认的提议。入库用了 propose 流程、或想先确认再落库时用。

    不带参数：列出待确认的提议清单（编号、标题、预检结果）。
    accept="1,2"：收下这几条，变成候选卡；reject="3"：丢弃这一条。
    序号是当前清单里的序号，收下或丢弃之前先不带参数看一次清单。
    """
    store = _open_store()

    def expand(refs: list[str]) -> list[str]:
        """序号只在一次运行里有效，先按当前清单换算成稳定的编号。"""
        order = [c.path.stem for c, _ in store.review_list()]
        out, unknown = [], []
        for ref in refs:
            if ref.isdigit():
                (out.append(order[int(ref) - 1]) if 1 <= int(ref) <= len(order) else unknown.append(ref))
            else:
                out.append(ref)
        if unknown:
            raise Invalid(f"序号 {', '.join(unknown)} 不在当前清单里（现在有 {len(order)} 条），先不带参数看清单")
        return out

    accept_refs, reject_refs = [r.strip() for r in (accept or "").split(",") if r.strip()], \
        [r.strip() for r in (reject or "").split(",") if r.strip()]
    if not accept_refs and not reject_refs:
        listing = store.review_list()
        return _payload({"pending": [{"n": number, "id": c.path.stem, "title": c.title,
                                      "summary": c.summary(),
                                      "reports": [r.as_dict() for r in reports]}
                                     for number, (c, reports) in enumerate(listing, 1)]})
    data: dict = {"ok": True}
    if reject_refs:
        dropped = expand(reject_refs)
        data["rejected"] = store.review_reject(dropped)
        data["rejected_ids"] = dropped
    if accept_refs:
        try:
            results, commit = store.review_accept(expand(accept_refs))
        except Blocked as exc:
            return _payload({"ok": False, "written": False,
                             "blocked": [{"item": label, "reports": [r.as_dict() for r in reports]}
                                         for label, reports in exc.items]})
        data["accepted"] = [r.as_dict() for r in results]
        data["commit"] = commit
    return _payload(data)


@mcp.tool()
def status() -> str:
    """看知识库的现状：各状态的卡片数、待确认的提议、反复在问的问题和缺口。
    决定下一步动作（收提议、补缺口）之前用。"""
    store = _open_store()
    signals = Signals(store.cfg)
    return _payload({"vault": str(store.cfg.vault), "counts": store.counts(),
                     "promotion_ready": store.promotion_count(),
                     "repeated": signals.repeated(), "open_gaps": signals.gaps()})


@mcp.tool()
def skills_promotable() -> str:
    """列出够格晋升为技能的做法卡。

    够格的条件：知识性质是「做法」、状态「生效中」、被验证有效（valid_count）达到 3 次、还没晋升过。
    返回每张卡的路径、标题、有效次数、适用条件。晋升前用它确认有哪些候选。
    """
    store = _open_store()
    candidates = [{"path": c.rel, "title": c.title, "valid_count": int(c.meta.get("valid_count") or 0),
                   "applies_when": str(c.meta.get("applies_when") or "")}
                  for c in store.promotion_candidates()]
    return _payload({"candidates": candidates})


@mcp.tool()
def promote_skill(card: str) -> str:
    """把一张够格的做法卡晋升为技能：生成 skills/<卡>/SKILL.md，并在卡上记 promoted_to。

    这是不可逆的写入（会生成文件并提交 git）。调用前必须先得到用户的明确同意，
    不要替用户擅自决定。不够格时会拒绝并说明缺什么（kind 不是做法、状态不是生效中、
    有效次数不足 3、已晋升过）。可用 skills_promotable 先确认。
    """
    store = _open_store()
    result = store.promote_to_skill(card)
    return _payload({"ok": True, **result.as_dict()})


def main() -> int:
    mcp.run(transport="stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
