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
    parser.add_argument("--in", dest="infile", metavar="FILE", help="UTF-8 的 JSON 文件：title body kind domain tags source origin applies_when sensitive related")
    parser.add_argument("--body-file", metavar="FILE", help="正文读自这个 UTF-8 文件；- 表示标准输入")
    parser.add_argument("--kind", help="知识性质：事实 / 做法 / 案例 / 参考")
    parser.add_argument("--domain", help="领域")
    parser.add_argument("--tags", help="标签，逗号分隔")
    parser.add_argument("--source", help="来源")
    parser.add_argument("--origin", help="出处，key=value,key=value（如 project=xx,step=S23）")
    parser.add_argument("--applies-when", dest="applies_when", help="做法卡的适用条件")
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
        sensitive=bool(args.sensitive or data.get("sensitive")),
        related=_split(args.related) if args.related is not None else [str(r) for r in data.get("related") or []],
    )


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
        f"  冻结区：{'、'.join(cfg.history_dirs) or '无'}",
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
    _emit(args, "\n".join([
        f"vault：{cfg.vault}",
        f"卡片目录：{cfg.cards_dir}    冻结区：{'、'.join(cfg.history_dirs) or '无'}    检索范围：{'、'.join(cfg.search_dirs())}",
        f"生效中 {counts['生效中']} · 候选 {counts['候选']} · 存疑 {counts['存疑']} · 历史 {counts['历史']}",
        f"待确认的提议：{counts['提议']} 条" + ("（kb review 看清单）" if counts["提议"] else ""),
    ]), {"vault": str(cfg.vault), "counts": counts})
    return _OK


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
    init.add_argument("--history-dir", action="append", help="冻结区里的旧目录，可重复")
    init.add_argument("--index-dir", action="append", help="参与查重与检索的目录，可重复；不填则只有卡片目录和冻结区")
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

    show = sub.add_parser("show", help="打印一张卡或一条提议的全文")
    show.add_argument("card")
    show.set_defaults(func=cmd_show)

    for name, text in (("promote", "转为生效中"), ("doubt", "标记为存疑"), ("restore", "恢复到之前的状态"), ("archive", "归档为历史")):
        p = sub.add_parser(name, help=text)
        p.add_argument("card", help="卡的路径、文件名或标题")
        p.set_defaults(func=_transition_cmd(name))

    valid = sub.add_parser("valid", help="记一次「用过且有效」")
    valid.add_argument("card")
    valid.add_argument("--origin", help="出处，key=value,key=value")
    valid.set_defaults(func=_transition_cmd("valid"))

    check = sub.add_parser("check", help="对已有的卡跑四项检查，只读")
    check.add_argument("card")
    check.set_defaults(func=cmd_check)

    status = sub.add_parser("status", help="各状态的卡片数和待确认的提议")
    status.set_defaults(func=cmd_status)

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
    except (Invalid, config.ConfigError, GitError) as exc:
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
