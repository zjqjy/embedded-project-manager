"""命令行入口。

给人用的：kb note "标题" "正文" --kind 事实 --domain 运维
给 AI 用的：把内容写进一个 UTF-8 的 JSON 文件，kb note --in 草稿.json
（命令行里传多行中文在 Windows 上容易被编码搞坏，文件最稳。）

退出码：0 成功；2 检查没过、没有写入；1 用法或状态错误。
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

from . import config, gitutil
from .checks import Report, format_reports, summarize
from .config import DEFAULT_CARDS_DIR
from .gitutil import GitError
from . import migrate
from .migrate import MigrateError
from .search import Search, chunks_of
from .signals import Signals
from .store import Blocked, Draft, Flags, Invalid, Store

_OK, _USAGE, _BLOCKED = 0, 1, 2


# ---------------------------------------------------------------- 输出

def _emit(args, text: str, data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=1) if args.json else text)


def _tail(commit: str | None) -> str:
    return f"（提交 {commit}）" if commit else "（没提交：这个目录不是 git 仓库）"


def _reports_text(reports: list[Report]) -> str:
    return "" if all(rep.ok and not rep.warnings for rep in reports) else "\n" + format_reports(reports)


def _blocked(args, exc: Blocked) -> int:
    data = {"ok": False, "written": False, "blocked": [{"item": label, "reports": [r.as_dict() for r in reports]} for label, reports in exc.items]}
    _emit(args, str(exc), data)
    return _BLOCKED


# ---------------------------------------------------------------- 参数

def _add_draft_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("title", nargs="?", help="标题：只写对象，结论放进正文第一行")
    parser.add_argument("body", nargs="?", help="正文，不含标题行")
    parser.add_argument("--in", dest="infile", metavar="FILE", help="UTF-8 的 JSON 文件：title body kind domain tags source origin applies_when overview sensitive related")
    parser.add_argument("--body-file", metavar="FILE", help="正文读自这个 UTF-8 文件；- 表示标准输入")
    parser.add_argument("--kind", help="知识性质：事实 / 做法 / 案例 / 参考")
    parser.add_argument("--domain", help="领域")
    parser.add_argument("--tags", help="标签，逗号分隔")
    parser.add_argument("--source", help="来源")
    parser.add_argument("--origin", help="出处，key=value,key=value（如 project=xx,step=S23）")
    parser.add_argument("--applies-when", dest="applies_when", help="做法卡的适用条件")
    parser.add_argument("--overview", action="store_true", help="这是一张主题总览：概括本领域（--domain）的一批卡。一个领域只能有一张")
    parser.add_argument("--related", help="相关的卡，逗号分隔（文件名或标题）")
    parser.add_argument("--sensitive", action="store_true", help="确认含敏感内容：卡片会标 sensitive: true，不送云端")
    parser.add_argument("--update", metavar="CARD", help="更新这张已有的卡（默认追加一段），不新建")
    parser.add_argument("--supersede", metavar="CARD", help="把这张旧卡重写成新卡")
    parser.add_argument("--new", action="store_true", help="确认和相似的卡是两件不同的事")
    parser.add_argument("--replace", action="store_true", help="配合 --update：整体替换正文")
    parser.add_argument("--dry-run", action="store_true", help="只跑检查、看会写到哪，不写文件")


def _split(text: str | None) -> list[str]:
    return [part.strip() for part in (text or "").split(",") if part.strip()]


def _key_values(text: str | None) -> dict:
    out: dict = {}
    for part in _split(text):
        key, sep, value = part.partition("=")
        if not sep or not key.strip():
            raise Invalid(f"--origin 要写成 key=value：{part}")
        out[key.strip()] = value.strip()
    return out


def _draft_from_args(args) -> Draft:
    data: dict = {}
    if args.infile:
        try:
            data = json.loads(Path(args.infile).read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as exc:
            raise Invalid(f"--in 的 JSON 解析失败：{exc}")
        if not isinstance(data, dict):
            raise Invalid("--in 的内容必须是一个 JSON 对象")
    body = args.body if args.body is not None else data.get("body")
    if args.body_file:
        raw = sys.stdin.buffer.read() if args.body_file == "-" else Path(args.body_file).read_bytes()
        body = raw.decode("utf-8-sig", "replace")
    return Draft(
        title=args.title if args.title is not None else data.get("title", ""),
        body=body or "",
        kind=args.kind or data.get("kind"),
        domain=args.domain or data.get("domain"),
        tags=_split(args.tags) if args.tags is not None else [str(t) for t in data.get("tags") or []],
        source=args.source or data.get("source") or "人工",
        origin=_key_values(args.origin) if args.origin is not None else dict(data.get("origin") or {}),
        applies_when=args.applies_when or data.get("applies_when"),
        # 总览：--overview 或 JSON 的 overview。写真表示「概括我自己的领域」，写领域名也行。
        overview_for=_overview_of(args, data, args.domain or data.get("domain")),
        sensitive=bool(args.sensitive or data.get("sensitive")),
        related=_split(args.related) if args.related is not None else [str(r) for r in data.get("related") or []],
    )


def _overview_of(args, data, domain) -> str | None:
    flag = bool(getattr(args, "overview", False)) or data.get("overview")
    if not flag:
        return None
    return str(flag) if isinstance(flag, str) and flag.strip() else (str(domain) if domain else "")


def _flags_from_args(args) -> Flags:
    return Flags(sensitive=bool(args.sensitive), update=args.update, supersede=args.supersede, new=bool(args.new), replace=bool(args.replace))


def _open_store(args) -> tuple[Store, bool]:
    vault = config.find_vault(args.vault)
    if vault is None:
        raise Invalid("找不到 vault：用 --vault 指定目录，或设置环境变量 KB_VAULT")
    cfg = config.load(vault)
    for warning in cfg.warnings:
        print(f"提示：{warning}", file=sys.stderr)
    if not cfg.initialized:
        raise Invalid(f"{vault} 还没初始化，先运行：kb init --vault \"{vault}\"")
    return Store(cfg), True


# ---------------------------------------------------------------- 命令

def cmd_init(args) -> int:
    if not args.vault:
        raise Invalid("init 需要用 --vault 指定目录")
    cfg = config.init(args.vault, cards_dir=args.cards_dir, history_dirs=args.history_dir or config.DEFAULT_HISTORY_DIRS,
                      index_dirs=args.index_dir or (args.cards_dir, *(args.history_dir or config.DEFAULT_HISTORY_DIRS)), force=args.force)
    keep = [cfg.inbox_dir / ".gitkeep", cfg.cards_path / ".gitkeep"]
    for path in keep:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    commit = gitutil.commit(cfg.vault, [cfg.config_path, *keep], "初始化知识库配置")
    if commit:
        how = f"（提交 {commit}）"
    elif gitutil.repo_root(cfg.vault) is None:
        how = "（没提交：这个目录不是 git 仓库）"
    else:
        how = "（没有需要提交的变化）"
    _emit(args, "\n".join([
        f"已在 {cfg.vault} 初始化{how}",
        f"  配置文件：{cfg.config_path}",
        f"  卡片目录：{cfg.cards_dir}",
        f"  旧卡存放处：{'、'.join(cfg.history_dirs) or '无'}",
        f"  检索范围：{'、'.join(cfg.search_dirs())}",
        "日记、目标这类不想被检索的目录，默认不在检索范围里；要加就编辑配置文件的 index_dirs。",
    ]), {"vault": str(cfg.vault), "config": str(cfg.config_path), "commit": commit})
    return _OK


def _preview(args, store: Store, *, proposal: bool) -> int:
    target, reports = store.preview(_draft_from_args(args), _flags_from_args(args), proposal=proposal)
    blocked = any(not rep.ok for rep in reports)
    text = f"{'不会写入' if blocked else '将写入'}：{target}\n（--dry-run，没有改任何文件）" + _reports_text(reports)
    _emit(args, text, {"ok": not blocked, "dry_run": True, "target": target, "reports": [r.as_dict() for r in reports]})
    return _BLOCKED if blocked else _OK


def cmd_note(args) -> int:
    store, _ = _open_store(args)
    if args.dry_run:
        return _preview(args, store, proposal=False)
    try:
        result = store.note(_draft_from_args(args), _flags_from_args(args))
    except Blocked as exc:
        return _blocked(args, exc)
    _emit(args, f"已写入候选卡：{result.rel}{_tail(result.commit)}" + _reports_text(result.reports),
          {"ok": True, **result.as_dict()})
    return _OK


def cmd_propose(args) -> int:
    store, _ = _open_store(args)
    if args.dry_run:
        return _preview(args, store, proposal=True)
    try:
        result = store.propose(_draft_from_args(args), _flags_from_args(args))
    except Blocked as exc:
        return _blocked(args, exc)
    _emit(args, f"已写入提议：{Path(result.rel).stem}{_tail(result.commit)}\n等批量确认：kb review" + _reports_text(result.reports),
          {"ok": True, **result.as_dict()})
    return _OK


def cmd_review(args) -> int:
    store, _ = _open_store(args)
    accept, reject = _split(args.accept), _split(args.reject)
    if not accept and not reject:
        listing = store.review_list()
        if not listing:
            _emit(args, "没有待确认的提议。", {"pending": []})
            return _OK
        order = [card.path.stem for card, _ in listing]
        lines = [f"待确认的提议 {len(listing)} 条"]
        data = []
        for number, (card, reports) in enumerate(listing, 1):
            meta = card.meta
            facts = " · ".join(str(x) for x in (meta.get("kind"), meta.get("domain"), meta.get("source")) if x)
            lines.append(f"{number}. {card.path.stem}  《{card.title}》  [{facts}]")
            if card.summary():
                lines.append(f"   {card.summary()}")
            lines.append("   预检：" + "  ".join(summarize(rep) for rep in reports))
            data.append({"n": number, "id": card.path.stem, "title": card.title, "reports": [r.as_dict() for r in reports]})
        lines.append(f"收：kb review --accept 1,2    丢：kb review --reject 3    看全文：kb show {order[0]}")
        _emit(args, "\n".join(lines), {"pending": data})
        return _OK

    def expand(refs: list[str]) -> list[str]:
        """清单里的序号只在那一次运行里有效，所以每次都按当前清单换算成稳定的编号。"""
        order = [card.path.stem for card, _ in store.review_list()]
        out, unknown = [], []
        for ref in refs:
            if ref.isdigit():
                (out.append(order[int(ref) - 1]) if 1 <= int(ref) <= len(order) else unknown.append(ref))
            else:
                out.append(ref)
        if unknown:
            raise Invalid(f"序号 {', '.join(unknown)} 不在当前清单里（现在有 {len(order)} 条），先运行 kb review 看清单")
        return out

    if reject:
        reject = expand(reject)
        commit = store.review_reject(reject)
        _emit(args, f"已丢弃 {len(reject)} 条提议{_tail(commit)}", {"ok": True, "rejected": reject, "commit": commit})
    if accept:
        try:
            results, commit = store.review_accept(expand(accept), _flags_from_args(args))
        except Blocked as exc:
            return _blocked(args, exc)
        names = "、".join(result.rel for result in results)
        _emit(args, f"已收下 {len(results)} 条提议{_tail(commit)}\n{names}", {"ok": True, "accepted": [r.as_dict() for r in results]})
    return _OK


def cmd_show(args) -> int:
    store, _ = _open_store(args)
    card = store.resolve(args.card)
    print(card.render())
    return _OK


def _transition_cmd(action):
    def run(args) -> int:
        store, _ = _open_store(args)
        try:
            if action == "valid":
                result = store.mark_valid(args.card, _key_values(args.origin) or None)
            elif action == "restore":
                result = store.transition(args.card, store.restore_target(args.card))
            else:
                result = store.transition(args.card, {"promote": "生效中", "doubt": "存疑", "archive": "历史"}[action])
        except Blocked as exc:
            return _blocked(args, exc)
        _emit(args, f"已处理：{result.rel}{_tail(result.commit)}", {"ok": True, "path": result.rel, "commit": result.commit})
        return _OK
    return run


def _open_search(args):
    store, _ = _open_store(args)
    return store, Search(store, signals=Signals(store.cfg))


def cmd_search(args) -> int:
    _, search = _open_search(args)
    result = search.search(args.query, domain=args.domain, kind=args.kind, limit=args.limit,
                           variants=_split(args.variants), include_history=bool(args.all))
    asked = search.signals.asked_count(args.query)
    data = {"query": args.query, "layer": result.layer, "widened_to": result.widened_to, "more": result.more,
            "hits": [h.as_dict() for h in result.hits], "nearby": [h.as_dict() for h in result.nearby],
            "asked_before": asked, "open_gaps": len(search.signals.gaps(999))}
    if result.found:
        lines = _hit_lines(result.hits)
        if result.widened_to:
            lines.insert(0, f"生效中和候选里没有，以下来自{result.widened_to}（是被搁置的卡）：")
        if result.more:
            lines.append(f"另有 {result.more} 张相关的卡没列出，要看请加 --limit。")
        text = "\n".join(lines)
    elif result.nearby:
        lines = [f"库里没有找到「{args.query}」。下面是最接近的几条，相近，但不是答案："]
        lines += _hit_lines(result.nearby)
        text = "\n".join(lines)
    else:
        text = f"库里没有找到「{args.query}」，也没有相近的卡。"
    if not result.found:
        text += "\n换个说法再试一次（--variants 加同义词或英文术语），或者把答案记进来（kb note）。已记下这个缺口。"
    if asked > 1:
        text += f"\n提示：这个问题问过 {asked} 次了，前面的结果可能一直没解决它。"
    _emit(args, text, data)
    return _OK


def _hit_lines(hits) -> list[str]:
    lines = []
    for number, hit in enumerate(hits, 1):
        status = f"{hit.status} · 总览" if hit.card.meta.get("overview_for") else hit.status
        facts = " · ".join(str(x) for x in (status, hit.card.meta.get("kind"), hit.card.meta.get("domain")) if x)
        note = "" if hit.exact else "（相近，不是答案）"
        lines.append(f"{number}. {hit.card.title}  [{facts}]{note}")
        where = f"「{hit.chunk.heading}」" if hit.chunk.heading else "开头"
        lines.append(f"   {where}：" + hit.chunk.text.replace("\n", "\n   "))
        if hit.status == "候选":
            lines[-1] += "\n   （尚未转正：内容可以用，但还没被验证过）"
    return lines


def cmd_read(args) -> int:
    store, _ = _open_store(args)
    card = store.resolve(args.card)
    chunks = chunks_of(card)
    if args.full and args.section:
        raise Invalid("--full 和 --section 只能用一个")
    if args.full:
        print(card.render())
        return _OK
    if args.section:
        wanted = args.section.strip().lower()
        chosen = next((c for c in chunks if c.heading.lower() == wanted), None) or \
            next((c for c in chunks if wanted in c.heading.lower()), None)
        if chosen is None:
            names = "、".join(c.heading for c in chunks if c.heading) or "（没有小节）"
            raise Invalid(f"「{card.title}」没有叫「{args.section}」的小节。它有：{names}")
    else:
        chosen = chunks[0]
    status = store.status_of(card)
    facts = " · ".join(str(x) for x in (status, card.meta.get("kind"), card.meta.get("domain")) if x)
    head = f"# {card.title}  [{facts}]"
    others = "、".join(c.heading for c in chunks[1:] if c.heading)
    # 切出来的块从小节标题那一行开始，原文照打即可。
    print(head + "\n\n" + chosen.text.rstrip())
    if others:
        print(f"\n（其他小节：{others}。看某一节用 --section，看整张卡用 --full）")
    return _OK


def cmd_check(args) -> int:
    store, _ = _open_store(args)
    reports = store.check(args.card)
    failed = [rep for rep in reports if not rep.ok]
    _emit(args, format_reports(reports) + ("\n没通过。" if failed else "\n全部通过。"),
          {"ok": not failed, "reports": [r.as_dict() for r in reports]})
    return _BLOCKED if failed else _OK


def cmd_status(args) -> int:
    store, _ = _open_store(args)
    counts = store.counts()
    cfg = store.cfg
    lines = [
        f"vault：{cfg.vault}",
        f"卡片目录：{cfg.cards_dir}    旧卡存放处：{'、'.join(cfg.history_dirs) or '无'}    检索范围：{'、'.join(cfg.search_dirs())}",
        f"生效中 {counts['生效中']} · 候选 {counts['候选']} · 存疑 {counts['存疑']} · 历史 {counts['历史']}",
        f"待确认的提议：{counts['提议']} 条" + ("（kb review 看清单）" if counts["提议"] else ""),
    ]
    lines += _overview_hints(store)
    promotion_ready = store.promotion_count()
    lines.append(f"做法卡够格晋升为技能：{promotion_ready} 张" + ("（kb skills 看清单）" if promotion_ready else ""))
    data = {"vault": str(cfg.vault), "counts": counts, "promotion_ready": promotion_ready}
    signals = Signals(cfg)
    repeated, gaps = signals.repeated(), signals.gaps()
    if repeated:
        lines.append("反复在问的问题（前面的结果可能没解决它）：" + "；".join(f"「{r['query']}」{r['count']} 次" for r in repeated[:5]))
    if gaps:
        lines.append(f"还没找到答案的问题：{len(gaps)} 个（kb gaps 看清单）")
    data.update({"repeated": repeated, "open_gaps": gaps})
    _emit(args, "\n".join(lines), data)
    return _OK


# 一个领域的卡到了这个数，就值得归纳一张总览（先看总览再决定读哪张，省上下文）
OVERVIEW_WORTH_AT = 5


def _overview_hints(store: Store) -> list[str]:
    """两句话：哪些领域已经有总览，哪些领域的卡多到该做一张了。"""
    live = [c for c in store.cards() if store.status_of(c) in ("生效中", "候选")]
    have = {}
    for card in live:
        if card.meta.get("overview_for"):
            have.setdefault(str(card.meta["overview_for"]), []).append(card.title)
    per_domain: dict[str, int] = {}
    for card in live:
        domain = str(card.meta.get("domain") or "")
        if domain:
            per_domain[domain] = per_domain.get(domain, 0) + 1
    ripe = sorted(d for d, n in per_domain.items() if n >= OVERVIEW_WORTH_AT and d not in have)
    out = []
    if have:
        out.append("已有总览的领域：" + "、".join(sorted(have)))
    if ripe:
        out.append(f"卡多到该做一张总览的领域（每张 ≥{OVERVIEW_WORTH_AT} 张卡，还没有总览）：" + "、".join(ripe) + "。做法：让 AI 读这个领域的卡，归纳成一张，用 kb propose --overview 提交")
    return out


def cmd_migrate(args) -> int:
    items = [name for name, flag in (("domains", args.domains), ("upgrade-em", args.upgrade_em),
                                     ("archive-emv2", args.archive_emv2), ("retire-scripts", args.retire_scripts)) if flag]
    vault = config.find_vault(args.vault)
    if vault is None:
        raise Invalid("找不到 vault：用 --vault 指定目录，或设置环境变量 KB_VAULT")
    return migrate.run(vault, args.project, items, apply=args.apply)


def cmd_gaps(args) -> int:
    store, _ = _open_store(args)
    signals = Signals(store.cfg)
    if args.resolve:
        gone = signals.resolve_gap(args.resolve)
        _emit(args, f"已从缺口清单里划掉「{args.resolve}」" + ("" if gone else "（它本来就不在清单里）"),
              {"ok": True, "resolved": gone})
        return _OK
    gaps = signals.gaps(args.limit)
    if not gaps:
        text = "缺口清单是空的：搜过的问题都找到了答案。"
    else:
        text = f"搜过但没找到答案的问题，新的在前（共 {len(gaps)} 个）：" + ("" if len(gaps) < args.limit else "，只列出前几个")
        text += "\n" + "\n".join(f"  {g['at'][:10]}  {g['q']}" for g in gaps)
        text += "\n补上答案后再搜一次会自动划掉，或用 kb gaps --resolve <问题>。"
    _emit(args, text, {"gaps": gaps})
    return _OK


def cmd_skills(args) -> int:
    store, _ = _open_store(args)
    cards = store.promotion_candidates()
    data = []
    lines = [f"够格晋升为技能的做法卡 {len(cards)} 张（kb skill <卡> 执行晋升）：" if cards
             else "没有够格晋升为技能的做法卡（条件：做法卡、状态生效中、被验证有效 ≥3 次）。"]
    for number, card in enumerate(cards, 1):
        count = int(card.meta.get("valid_count") or 0)
        applies = str(card.meta.get("applies_when") or "")
        lines.append(f"{number}. {card.path.stem}  《{card.title}》  有效 {count} 次 · 适用：{applies}")
        data.append({"n": number, "path": card.rel, "title": card.title,
                     "valid_count": count, "applies_when": applies})
    _emit(args, "\n".join(lines), {"candidates": data})
    return _OK


def cmd_skill(args) -> int:
    store, _ = _open_store(args)
    result = store.promote_to_skill(args.card)
    _emit(args, f"已生成技能：{result.rel}{_tail(result.commit)}",
          {"ok": True, **result.as_dict()})
    return _OK


def cmd_install(args) -> int:
    from .install import run as install_run
    code, lines, data = install_run(args)
    _emit(args, "\n".join(lines), data)
    return code


# ---------------------------------------------------------------- 入口

# 这两个是全局选项：写在子命令前后都行（kb --vault X note … 和 kb note … --vault X 等价）。
_GLOBAL = {
    "vault": dict(metavar="DIR", default=None, help="vault 目录；不填则按 KB_VAULT > 向上找 .kb/ > ~/.kb/config.toml 的顺序找"),
    "json": dict(action="store_true", default=False, help="输出 JSON"),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kb", description="知识库核心：Markdown 卡片的入库、检查与状态流转")
    parser.add_argument("--vault", **_GLOBAL["vault"])
    parser.add_argument("--json", **_GLOBAL["json"])
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="在 vault 里建立配置和卡片目录")
    init.add_argument("--cards-dir", default=DEFAULT_CARDS_DIR)
    init.add_argument("--history-dir", action="append", help="旧卡的存放处，程序不往这里写新卡；可重复")
    init.add_argument("--index-dir", action="append", help="参与查重与检索的目录，可重复；不填则只有卡片目录和旧卡目录")
    init.add_argument("--force", action="store_true", help="重写已有的配置")
    init.set_defaults(func=cmd_init)

    for name, func, text in (("note", cmd_note, "直接写入一张候选卡（你主动要记的）"),
                             ("propose", cmd_propose, "写入一条提议，等批量确认")):
        p = sub.add_parser(name, help=text)
        _add_draft_args(p)
        p.set_defaults(func=func)

    review = sub.add_parser("review", help="看待确认的提议；--accept 收下，--reject 丢弃")
    review.add_argument("--accept", metavar="N[,N]", help="要收下的提议，清单里的序号或编号")
    review.add_argument("--reject", metavar="N[,N]", help="要丢弃的提议，序号或编号")
    review.add_argument("--sensitive", action="store_true")
    review.add_argument("--update", metavar="CARD")
    review.add_argument("--supersede", metavar="CARD")
    review.add_argument("--new", action="store_true")
    review.add_argument("--replace", action="store_true", help="配合 --update：整体替换那张卡的正文")
    review.set_defaults(func=cmd_review)

    show = sub.add_parser("show", help="打印一张卡或一条提议的全文（等同 kb read --full）")
    show.add_argument("card")
    show.set_defaults(func=cmd_show)

    search = sub.add_parser("search", help="搜库里的知识；每条结果自带最相关的小节")
    search.add_argument("query", help="问题或关键词")
    search.add_argument("--domain", help="只在这个领域里找")
    search.add_argument("--kind", help="只找这种知识性质：事实 / 做法 / 案例 / 参考")
    search.add_argument("--limit", type=int, default=5, help="最多返回几条，默认 5")
    search.add_argument("--variants", help="检索变体，逗号分隔：同义词、英文术语、上位词")
    search.add_argument("--all", action="store_true", help="把被搁置的存疑卡和历史卡也一起搜")
    search.set_defaults(func=cmd_search)

    read = sub.add_parser("read", help="读一张卡：默认只读开头，按小节读，要看整张加 --full")
    read.add_argument("card", help="卡的路径、文件名或标题")
    read.add_argument("--section", help="只读这一节（小节名，可以只写一部分）")
    read.add_argument("--full", action="store_true", help="读整张卡，含前言")
    read.set_defaults(func=cmd_read)

    for name, text in (("promote", "转为生效中"), ("doubt", "标记为存疑"), ("restore", "恢复到之前的状态"), ("archive", "归档为历史")):
        p = sub.add_parser(name, help=text)
        p.add_argument("card", help="卡的路径、文件名或标题")
        p.set_defaults(func=_transition_cmd(name))

    valid = sub.add_parser("valid", help="记一次「用过且有效」")
    valid.add_argument("card")
    valid.add_argument("--origin", help="出处，key=value,key=value")
    valid.set_defaults(func=_transition_cmd("valid"))

    skills = sub.add_parser("skills", help="列出够格晋升为技能的做法卡（做法卡、生效中、被验证有效 ≥3 次）")
    skills.set_defaults(func=cmd_skills)

    skill = sub.add_parser("skill", help="把一张够格的做法卡生成技能文件（skills/<卡>/SKILL.md）")
    skill.add_argument("card", help="够格晋升的做法卡的路径、文件名或标题")
    skill.set_defaults(func=cmd_skill)

    check = sub.add_parser("check", help="对已有的卡跑四项检查，只读")
    check.add_argument("card")
    check.set_defaults(func=cmd_check)

    status = sub.add_parser("status", help="各状态的卡片数、待确认的提议、哪些领域该做总览")
    status.set_defaults(func=cmd_status)

    gaps = sub.add_parser("gaps", help="搜过但没找到答案的问题：知识库最该补的地方")
    gaps.add_argument("--limit", type=int, default=20, help="最多列几条，默认 20")
    gaps.add_argument("--resolve", metavar="问题", help="这个问题已经有了答案，从清单里划掉")
    gaps.set_defaults(func=cmd_gaps)

    migrate_p = sub.add_parser("migrate", help="存量迁移与清理（S23-G）：默认 dry-run，--apply 才真做")
    migrate_p.add_argument("--domains", action="store_true", help="给旧卡补上缺失的 domain（从一级目录名推断）")
    migrate_p.add_argument("--upgrade-em", dest="upgrade_em", action="store_true", help="升级项目的 .em/（复用 emstate.py doctor）")
    migrate_p.add_argument("--archive-emv2", dest="archive_emv2", action="store_true", help="项目 .emv2/ 复制到 .em/history/ 核对后删除")
    migrate_p.add_argument("--retire-scripts", dest="retire_scripts", action="store_true", help="vault 里被取代的旧脚本与宪法移到 _retired/")
    migrate_p.add_argument("--project", metavar="DIR", help="项目根目录（--upgrade-em 和 --archive-emv2 需要）")
    migrate_p.add_argument("--apply", action="store_true", help="真做（默认 dry-run 只报告；真做前先备份到 .kb/migrate-backup/）")
    migrate_p.set_defaults(func=cmd_migrate)

    install = sub.add_parser("install", help="装好 kb 并给各平台分发薄说明与 MCP 配置（默认 dry-run，--apply 才动文件）")
    from .install import add_arguments as _install_args
    _install_args(install)
    install.set_defaults(func=cmd_install)

    # 让全局选项也能写在子命令后面。子命令上的默认值用 SUPPRESS：没给时这个属性
    # 根本不出现，主命令的值得以保留；给了就正常覆盖。不需要事后合并。
    for child in sub.choices.values():
        child.add_argument("--vault", **{**_GLOBAL["vault"], "default": argparse.SUPPRESS})
        child.add_argument("--json", **{**_GLOBAL["json"], "default": argparse.SUPPRESS})
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (Invalid, config.ConfigError, GitError, MigrateError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        if "找不到 vault" in str(exc):
            print('用法：kb --vault <目录> <命令>；或设置环境变量 KB_VAULT', file=sys.stderr)
        return _USAGE
    except Exception as exc:  # 程序自己的毛病：说清楚是程序的错，别甩一堆调用栈
        print(f"程序出错了，这是 kb 的缺陷，不是你的用法有问题：{type(exc).__name__}: {exc}", file=sys.stderr)
        print(f"请把下面的信息反馈给维护者：\n{traceback.format_exc()}", file=sys.stderr)
        return _USAGE


if __name__ == "__main__":
    raise SystemExit(main())
