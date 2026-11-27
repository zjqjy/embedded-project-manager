"""状态流转与写入。

文件是事实：每次写入、每次状态变化都落到文件，并提交一次 git。
收件箱里的提议也是文件（.kb/inbox/），点头之后才变成卡片目录里的候选卡。

    提议 ──收下──▶ 候选 ──转正──▶ 生效中
      │             │ ▲            │
      丢弃          存疑 ◀────────┤
                    │      恢复    │
                    └──归档──▶ 历史

提交信息用平常的话写动作，不带工具名或 AI 字样。
"""
from __future__ import annotations

import datetime as dt
import functools
import hashlib
import os
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from . import frontmatter as fm
from . import gitutil
from .card import DRIVE_RE, TITLE_RE, Card, canonical_status, card_filename, parse_attachments, read_card, relpath, safe_filename
from .checks import (
    Report,
    check_attachments,
    check_sensitive,
    check_style,
    duplicate_report,
    format_reports,
)
from .checks import Duplicates
from .config import INBOX_DIRNAME, KB_DIRNAME, Config

HOWTO = "做法"
SOURCE_MANUAL = "人工"
SOURCE_CHAT = "对话快捕"
SOURCE_PROPOSAL = "AI提议"
SOURCE_REWRITE = "旧卡重写"

# 做法卡晋升为技能的门槛：状态生效中、被验证有效达到这个次数。
PROMOTE_MIN_VALID = 3
SKILLS_DIRNAME = "skills"
# 卡片里这些小节算「已知坑」，生成技能文件时单独归到「已知坑」一节。
PITFALL_HINTS = ("坑", "注意")

# 允许的状态变化。收件箱里的「提议」走 review --accept / --reject，不在这里。
ALLOWED = {
    "候选": ("生效中", "存疑", "历史"),
    "生效中": ("存疑", "历史"),
    "存疑": ("候选", "生效中", "历史"),
    "历史": ("候选",),
}
_ACTION = {
    ("候选", "生效中"): "转为生效中",
    ("候选", "存疑"): "标记为存疑",
    ("候选", "历史"): "归档为历史",
    ("生效中", "存疑"): "标记为存疑",
    ("生效中", "历史"): "归档为历史",
    ("存疑", "候选"): "恢复为候选",
    ("存疑", "生效中"): "恢复为生效中",
    ("存疑", "历史"): "归档为历史",
    ("历史", "候选"): "恢复为候选",
}


class Invalid(Exception):
    """用法或状态不合法：找不到卡、不能这样跳转、参数矛盾。"""


class Blocked(Exception):
    """检查没过，没有写入任何文件。"""

    def __init__(self, items: list[tuple[str, list[Report]]]):
        self.items = items
        super().__init__(format_blocked(items))


def format_blocked(items: list[tuple[str, list[Report]]]) -> str:
    lines = ["没有写入，下面的检查没通过："]
    for label, reports in items:
        if label:
            lines.append(f"[{label}]")
        lines.extend("   " + line for line in format_reports(reports).splitlines())
    return "\n".join(lines)


def fresh_view(method):
    """公开操作的前后都丢掉缓存。

    进来时清：用户可能刚在 Obsidian 里新建或改了卡，要先看到磁盘上的现状。
    出去时清：操作结束了，缓存不该留到下一次调用。这样直接调 resolve() 这类
    被流程共用的方法，也不会拿到上一次操作留下的旧列表。
    中间不清：同一次操作里反复查重、找卡不必重扫磁盘，也不会和自己刚写的打架。
    """
    @functools.wraps(method)
    def wrapped(self, *args, **kwargs):
        self._invalidate()
        try:
            return method(self, *args, **kwargs)
        finally:
            self._invalidate()
    return wrapped


@dataclass
class Draft:
    """一张还没写到磁盘上的卡。"""

    title: str = ""
    body: str = ""
    kind: str | None = None
    domain: str | None = None
    tags: list[str] = field(default_factory=list)
    source: str = SOURCE_MANUAL
    origin: dict = field(default_factory=dict)
    applies_when: str | None = None
    overview_for: str | None = None   # 主题总览卡：概括的是哪个领域。留空表示不是总览
    sensitive: bool = False
    related: list[str] = field(default_factory=list)


@dataclass
class Flags:
    """一次写入的放行选项。"""

    sensitive: bool = False
    update: str | None = None
    supersede: str | None = None
    new: bool = False
    replace: bool = False


@dataclass
class Result:
    rel: str
    commit: str | None
    reports: list[Report]

    def as_dict(self) -> dict:
        return {"path": self.rel, "commit": self.commit, "reports": [r.as_dict() for r in self.reports]}


def normalize_draft(draft: Draft) -> Draft:
    """整理草稿：去首尾空白；正文开头若带了一级标题就去掉（标题单独存）。"""
    body = (draft.body or "").replace("\r\n", "\n").strip()
    title = re.sub(r"\s+", " ", draft.title or "").strip()
    heading = TITLE_RE.match(body)
    if heading:
        title = title or heading.group(1).strip()
        body = body[heading.end():].lstrip("\n")
    tags: list[str] = []
    for tag in draft.tags or []:
        text = str(tag).strip()
        if text and text not in tags:
            tags.append(text)
    origin = {str(k): (v if isinstance(v, (dict, list)) else str(v)) for k, v in (draft.origin or {}).items()}
    return replace(
        draft, title=title, body=body, tags=tags, origin=origin,
        kind=(draft.kind or "").strip() or None,
        domain=(draft.domain or "").strip() or None,
        applies_when=(draft.applies_when or "").strip() or None,
        # 总览标记可以是开关或一个领域名。开关（真）表示「概括我自己的领域」，
        # 这里先留一个空串占位——不能变成 None，否则「是总览」这个信息就丢了；领域在检查那一步填。
        overview_for=(None if not draft.overview_for else
                      "" if draft.overview_for is True else str(draft.overview_for).strip()),
    )


def draft_from_card(card: Card, source: str | None = None) -> Draft:
    meta = card.meta
    return Draft(
        title=card.title,
        body=card.body_without_title().rstrip(),
        kind=str(meta.get("kind")) if meta.get("kind") else None,
        domain=str(meta.get("domain")) if meta.get("domain") else None,
        tags=[str(t) for t in meta.get("tags") or []],
        source=source or str(meta.get("source") or SOURCE_MANUAL),
        origin=dict(meta.get("origin") or {}),
        applies_when=str(meta.get("applies_when")) if meta.get("applies_when") else None,
        overview_for=str(meta.get("overview_for")) if meta.get("overview_for") else None,
        sensitive=bool(meta.get("sensitive")),
    )


def check_schema(draft: Draft, cfg: Config) -> Report:
    rep = Report("格式")
    if not draft.kind:
        rep.errors.append("缺少知识性质（kind），只能是：" + " / ".join(cfg.kinds))
    elif draft.kind not in cfg.kinds:
        rep.errors.append(f"不认识的知识性质「{draft.kind}」，只能是：{' / '.join(cfg.kinds)}")
    if not draft.domain:
        rep.errors.append("缺少领域（domain）")
    if draft.kind == HOWTO and not draft.applies_when:
        rep.errors.append("做法卡必须写适用条件（applies_when）：它在什么情况下才成立")
    if draft.overview_for and draft.overview_for != draft.domain:
        rep.errors.append(f"总览卡概括的是「{draft.overview_for}」，自己的领域却写成了「{draft.domain}」。两者要一致")
    return rep


TODAY_ENV = "KB_TODAY"


def _today_from_env() -> dt.date | None:
    """环境变量 KB_TODAY（YYYY-MM-DD）：测试用它把「今天」固定下来，免得结果随日期变。格式不对就当没设。"""
    raw = os.environ.get(TODAY_ENV, "").strip()
    try:
        return dt.date.fromisoformat(raw) if raw else None
    except ValueError:
        return None


class Store:
    def __init__(self, cfg: Config, today: dt.date | None = None):
        self.cfg = cfg
        self.vault = cfg.vault
        # 日期决定卡片的文件名和「今天」的记录。没传时看环境变量 KB_TODAY（测试用它固定日期），再退回当天。
        self.today = today or _today_from_env() or dt.date.today()
        self._cards: list[Card] | None = None
        self._names: dict[str, list[Path]] | None = None

    # ---------------------------------------------------------------- 读

    def _invalidate(self) -> None:
        self._cards = None
        self._names = None

    def cards(self) -> list[Card]:
        if self._cards is None:
            out: list[Card] = []
            for name in self.cfg.search_dirs():
                base = self.vault / name
                if not base.is_dir():
                    continue
                for path in sorted(base.rglob("*.md")):
                    if any(part.startswith(".") for part in path.relative_to(base).parts):
                        continue
                    out.append(read_card(path, self.vault))
            self._cards = out
        return self._cards

    def pending(self) -> list[Card]:
        inbox = self.cfg.inbox_dir
        if not inbox.is_dir():
            return []
        return [read_card(path, self.vault) for path in sorted(inbox.glob("*.md"))]

    def status_of(self, card: Card) -> str:
        if card.rel.startswith(f"{KB_DIRNAME}/{INBOX_DIRNAME}/"):
            return "提议"
        return canonical_status(card.meta, card.rel, self.cfg)

    @fresh_view
    def counts(self) -> dict:
        tally = Counter(self.status_of(card) for card in self.cards())
        return {**{state: tally.get(state, 0) for state in ("生效中", "候选", "存疑", "历史")}, "提议": len(self.pending())}

    @fresh_view
    def resolve(self, ref: str) -> Card:
        """按路径、文件名、文件名主干、标题或提议编号找卡。"""
        ref = (ref or "").strip()
        if not ref:
            raise Invalid("没有指定卡片")
        inbox = self.cfg.inbox_dir / f"{ref}.md"
        if inbox.is_file():
            return read_card(inbox, self.vault)
        given = Path(ref)
        candidate = given if given.is_absolute() else self.vault / ref
        if candidate.is_file():
            return read_card(candidate, self.vault)
        if candidate.suffix.lower() != ".md" and candidate.with_suffix(".md").is_file():
            return read_card(candidate.with_suffix(".md"), self.vault)
        want = ref.replace("\\", "/").strip("/")
        cards = self.cards()
        everything = (*cards, *self.pending())
        for card in everything:
            if card.rel == want or card.path.name == ref:
                return card
        for card in everything:
            if card.path.name.lower() == want.lower() or card.path.stem.lower() == want.lower():
                return card
        # 按标题找只在卡片里找：提议用编号或路径引用。
        # 否则一条还没收下的提议，会让一张同名的正经卡没法按标题操作。
        same_title = [card for card in cards if card.title.strip().lower() == ref.lower()]
        # 历史卡排在后面：重写一张旧卡之后，新旧两张标题相同，按标题要找的是新的那张。
        # 只有历史卡才叫这个名字时，它也会被找到。
        titled = [card for card in same_title if self.status_of(card) != "历史"] or same_title
        if len(titled) == 1:
            return titled[0]
        if titled:
            raise Invalid(f"有 {len(titled)} 张卡都叫「{ref}」，请改用路径或文件名指定")
        raise Invalid(f"找不到卡片或提议：{ref}")

    def _inbox_card(self, ref: str) -> Card:
        path = self.cfg.inbox_dir / f"{ref.strip()}.md"
        if not path.is_file():
            raise Invalid(f"找不到这条提议：{ref}")
        return read_card(path, self.vault)

    def names(self) -> dict[str, list[Path]]:
        """整个 vault 的文件名索引，用来解析只写了文件名的链接。隐藏目录不进索引。"""
        if self._names is None:
            index: dict[str, list[Path]] = {}
            for root, dirs, files in os.walk(self.vault):
                dirs[:] = [d for d in dirs if not d.startswith(".") and d != "node_modules"]
                for name in files:
                    path = Path(root) / name
                    index.setdefault(name.lower(), []).append(path)
                    index.setdefault(path.stem.lower(), []).append(path)
            self._names = index
        return self._names

    def _resolver(self, card_dir: Path):
        """把链接目标解析成磁盘上的文件；找不到返回 None。"""
        def resolve(target: str) -> Path | None:
            names = self.names()
            clean = unquote(target.split("#", 1)[0].split("?", 1)[0].strip())
            if not clean:
                return None
            if DRIVE_RE.match(clean) or clean.startswith(("\\\\", "//")):
                path = Path(clean)
                return path if path.is_file() else None
            if clean.startswith("/"):
                path = self.vault / clean.lstrip("/")
                return path if path.is_file() else None
            path = card_dir / clean
            if path.is_file():
                return path
            name = PurePosixPath(clean.replace("\\", "/")).name
            suffix = PurePosixPath(name).suffix.lower()
            hits = names.get(name.lower()) or names.get(PurePosixPath(name).stem.lower()) or []
            for hit in hits:
                if not suffix or hit.suffix.lower() == suffix:
                    return hit
            return None

        return resolve

    # ---------------------------------------------------------------- 检查

    def _evaluate(
        self, draft: Draft, *, card_dir: Path, blocking_duplicates: bool,
        exclude: set[str] | None = None, title_is_new: bool = True, flags: Flags | None = None,
    ) -> tuple[list[Report], list[tuple[str, int]]]:
        flags = flags or Flags()
        if flags.sensitive:
            # 用户确认了是敏感内容：卡片一律打标。检查没识别出来（漏报）时也听用户的。
            draft.sensitive = True
        schema = check_schema(draft, self.cfg)   # 先查：总览写的领域和自己的领域是否矛盾
        if draft.overview_for is not None:
            # 是总览。概括的领域默认就是它自己的领域，写总览时不必重复写一遍。
            # 这一步要放在检查之后：先改成一致，就永远查不出矛盾了。
            draft.overview_for = draft.domain or draft.overview_for
        if draft.overview_for:
            # 一个领域只能有一张总览：两张互相覆盖，检索时不知道该把哪张放前面。
            # 更新或重写那张总览本身不算重复，所以把正在改的这张排除掉。
            others = [c for c in self.cards() if c.meta.get("overview_for") == draft.overview_for
                      and self.status_of(c) != "历史" and c.rel not in (exclude or ())]
            if others:
                schema.errors.append(f"领域「{draft.overview_for}」已经有一张总览了：{others[0].rel}。要改它用 --update，要换掉它用 --supersede")
        style = check_style(draft.title, draft.body, self.cfg.title_max_cjk, title_is_new)
        sensitive = check_sensitive(draft.title + "\n" + draft.body, self.cfg.sensitive_extra)
        if not sensitive.ok and draft.sensitive:
            sensitive = Report("敏感", warnings=["含敏感内容，已标记 sensitive: true，不送任何云端处理"])
        # 查重只在在用的卡里找。历史的卡是被淘汰的内容，新卡和它像是正常的：
        # 重写一张旧卡之后，旧卡当场成为历史，同一主题的新卡不该再被它挡住。
        live = (c for c in self.cards() if self.status_of(c) != "历史")
        matches = Duplicates(((c.rel, c.title, c.path.stem) for c in live), exclude or ()).find(draft.title)
        let_through = bool(flags.update or flags.supersede or flags.new)
        duplicate = duplicate_report(matches, blocking=blocking_duplicates and not let_through)
        attachments = check_attachments(parse_attachments(draft.body), self._resolver(card_dir))
        return [schema, style, sensitive, duplicate, attachments], matches

    # ---------------------------------------------------------------- 写：候选卡

    def _candidate_meta(self, draft: Draft, *, source: str, replaces: str | None = None) -> dict:
        iso = self.today.isoformat()
        meta: dict = {"aliases": [draft.title], "kind": draft.kind, "domain": draft.domain,
                      "status": "候选", "created": iso, "updated": iso}
        if draft.tags:
            meta["tags"] = draft.tags
        meta["source"] = source
        if replaces:
            meta["replaces"] = replaces
        if draft.origin:
            meta["origin"] = draft.origin
        if draft.sensitive:
            meta["sensitive"] = True
        if draft.kind == HOWTO:
            meta["applies_when"] = draft.applies_when
        if draft.overview_for:
            meta["overview_for"] = draft.overview_for
        return meta

    def _with_related(self, body: str, related: list[str]) -> str:
        if not related:
            return body
        lines = [f"- [[{self.resolve(ref).path.stem}]]" if self._quietly(ref) else f"- {ref}（没找到同名卡，待补链）" for ref in related]
        heading = re.search(r"(?m)^## 相关[ \t]*$", body)
        if heading:
            return body[:heading.end()] + "\n\n" + "\n".join(lines) + body[heading.end():]
        return body.rstrip() + "\n\n## 相关\n\n" + "\n".join(lines) + "\n"

    def _quietly(self, ref: str) -> Card | None:
        try:
            return self.resolve(ref)
        except Invalid:
            return None

    def _unique_path(self, directory: Path, filename: str) -> Path:
        path = directory / filename
        number = 2
        while path.exists():
            path = directory / f"{PurePosixPath(filename).stem}-{number}.md"
            number += 1
        return path

    def _write(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        self._invalidate()

    def _place_candidate(self, draft: Draft, reports: list[Report], *, source: str, replaces: str | None = None) -> tuple[Result, Path]:
        meta = self._candidate_meta(draft, source=source, replaces=replaces)
        body = self._with_related(f"# {draft.title}\n\n{draft.body}\n", draft.related)
        path = self._unique_path(self.cfg.cards_path, card_filename(self.today.isoformat(), draft.title))
        self._write(path, fm.render(meta) + "\n" + body)
        return Result(relpath(path, self.vault), None, reports), path

    # ---------------------------------------------------------------- 写：对外入口

    @fresh_view
    def preview(self, draft: Draft, flags: Flags | None, *, proposal: bool) -> tuple[str, list[Report]]:
        """只跑检查、算出会写到哪，不落盘。"""
        draft = normalize_draft(draft)
        flags = flags or Flags()
        if flags.update and flags.supersede:
            raise Invalid("--update 和 --supersede 只能用一个")
        if flags.update:
            target = self.resolve(flags.update)
            reports, _ = self._evaluate(self._merged(target, draft), card_dir=target.path.parent,
                                        blocking_duplicates=True, exclude={target.rel}, title_is_new=False,
                                        flags=Flags(sensitive=flags.sensitive))
            return f"更新 {target.rel}（{'整体替换' if flags.replace else '追加一段'}）", reports
        if flags.supersede:
            target = self.resolve(flags.supersede)
            reports, _ = self._evaluate(draft, card_dir=self.cfg.cards_path, blocking_duplicates=True,
                                        exclude={target.rel}, flags=Flags(sensitive=flags.sensitive))
            return f"把 {target.rel} 重写成新卡", reports
        if proposal:
            reports, _ = self._evaluate(draft, card_dir=self.cfg.cards_path, blocking_duplicates=False, flags=flags)
            return f"提议 {self._proposal_id(draft, claim=False)}", reports
        reports, _ = self._evaluate(draft, card_dir=self.cfg.cards_path, blocking_duplicates=True, flags=flags)
        return f"候选卡 {card_filename(self.today.isoformat(), draft.title)}", reports

    @fresh_view
    def note(self, draft: Draft, flags: Flags | None = None) -> Result:
        """你主动要记的：检查通过就直接成为候选卡。"""
        draft = normalize_draft(draft)
        flags = flags or Flags()
        if flags.update and flags.supersede:
            raise Invalid("--update 和 --supersede 只能用一个")
        if flags.update:
            return self.update(flags.update, draft, flags)
        if flags.supersede:
            return self.supersede(flags.supersede, draft, flags)
        reports, _ = self._evaluate(draft, card_dir=self.cfg.cards_path, blocking_duplicates=True, flags=flags)
        if any(not rep.ok for rep in reports):
            raise Blocked([("", reports)])
        result, path = self._place_candidate(draft, reports, source=draft.source)
        result.commit = gitutil.commit(self.vault, [path], f"新增知识卡「{draft.title}」")
        return result

    def _proposal_id(self, draft: Draft, *, claim: bool = True) -> str:
        """提议编号：日期 + 当天第几条 + 两位哈希。

        序号按创建顺序递增，清单的顺序才稳定、可预期；哈希用来区分同一秒内的两条。
        计数记在 .kb/counter 里，收下或丢弃之后也不回退，这样序号不会重复。
        claim=False 时只算不占：预览不该改动任何东西。
        """
        day = self.today.strftime("%Y%m%d")
        counter_file = self.cfg.counter_file
        counts: dict[str, str] = {}
        if counter_file.is_file():
            for line in counter_file.read_text(encoding="utf-8").splitlines():
                key, _, value = line.partition(" ")
                if key.strip() and value.strip():
                    counts[key.strip()] = value.strip()
        number = int(counts.get(day, "0")) + 1
        if claim:
            counts[day] = str(number)
            self.cfg.kb_dir.mkdir(parents=True, exist_ok=True)
            counter_file.write_text("".join(f"{key} {counts[key]}\n" for key in sorted(counts)), encoding="utf-8", newline="\n")
        digest = hashlib.sha1((draft.title + "\n" + draft.body).encode("utf-8")).hexdigest()[:2]
        candidate = f"p-{day}-{number:03d}{digest}"
        suffix = 2
        while (self.cfg.inbox_dir / f"{candidate}.md").exists():
            candidate, suffix = f"p-{day}-{number:03d}{digest}-{suffix}", suffix + 1
        return candidate

    @fresh_view
    def propose(self, draft: Draft, flags: Flags | None = None) -> Result:
        """AI 的提议：进收件箱，等批量确认。查重在这里只提示，收入时才拦。"""
        draft = normalize_draft(draft)
        flags = flags or Flags()
        reports, _ = self._evaluate(draft, card_dir=self.cfg.cards_path, blocking_duplicates=False, flags=flags)
        if any(not rep.ok for rep in reports):
            raise Blocked([("", reports)])
        meta = self._candidate_meta(draft, source=SOURCE_PROPOSAL)
        meta["status"] = "提议"
        path = self.cfg.inbox_dir / f"{self._proposal_id(draft)}.md"
        self._write(path, fm.render(meta) + "\n" + self._with_related(f"# {draft.title}\n\n{draft.body}\n", draft.related))
        # 计数器和提议一起提交：它决定下一条提议的序号，不进 git 的话换台机器就会撞号。
        return Result(relpath(path, self.vault),
                      gitutil.commit(self.vault, [path, self.cfg.counter_file], f"新增提议「{draft.title}」"), reports)

    @fresh_view
    def review_list(self) -> list[tuple[Card, list[Report]]]:
        out = []
        for card in self.pending():
            reports, _ = self._evaluate(draft_from_card(card), card_dir=self.cfg.cards_path, blocking_duplicates=False)
            out.append((card, reports))
        return out

    @fresh_view
    def review_accept(self, refs: list[str], flags: Flags | None = None) -> tuple[list[Result], str | None]:
        """收下提议：全部检查通过才动，一批一次提交。"""
        flags = flags or Flags()
        cards = [self._inbox_card(ref) for ref in refs]
        if len(cards) > 1 and (flags.update or flags.supersede):
            raise Invalid("一次只能对一条提议指定 --update 或 --supersede")
        ready: list[tuple[Card, Draft, list[Report]]] = []
        failed: list[tuple[str, list[Report]]] = []
        for card in cards:
            draft = draft_from_card(card)
            draft.sensitive = draft.sensitive or flags.sensitive
            reports, _ = self._evaluate(draft, card_dir=self.cfg.cards_path, blocking_duplicates=True, flags=flags)
            if all(rep.ok for rep in reports):
                ready.append((card, draft, reports))
            else:
                failed.append((card.path.stem, reports))
        if failed:
            raise Blocked(failed)
        results, touched, titles = [], [], []
        for card, draft, reports in ready:
            if flags.supersede:
                target = self.resolve(flags.supersede)
                result, path = self._place_candidate(draft, reports, source=SOURCE_REWRITE, replaces=target.rel)
                touched += [path, self._mark_superseded(target, path)]
            elif flags.update:
                target = self.resolve(flags.update)
                touched.append(self._append(target, draft, Flags(replace=flags.replace)))
                result = Result(target.rel, None, reports)
            else:
                result, path = self._place_candidate(draft, reports, source=SOURCE_PROPOSAL)
                touched.append(path)
            results.append(result)
            titles.append(draft.title)
            touched.append(card.path)
            card.path.unlink()
        self._invalidate()
        names = "".join(f"「{t}」" for t in titles)
        commit = gitutil.commit(self.vault, touched, f"收下 {len(ready)} 条提议：{names}")
        for result in results:
            result.commit = commit
        return results, commit

    @fresh_view
    def review_reject(self, refs: list[str]) -> str | None:
        paths = [self._inbox_card(ref).path for ref in refs]
        titles = [read_card(path, self.vault).title for path in paths]
        for path in paths:
            path.unlink()
        self._invalidate()
        return gitutil.commit(self.vault, paths, "丢弃提议：" + "".join(f"「{t}」" for t in titles))

    # ---------------------------------------------------------------- 写：已有的卡

    def _merged(self, card: Card, draft: Draft) -> Draft:
        keep = lambda key: str(card.meta.get(key)) if card.meta.get(key) else None
        return replace(draft, title=card.title, kind=draft.kind or keep("kind"), domain=draft.domain or keep("domain"),
                       applies_when=draft.applies_when or keep("applies_when"),
                       overview_for=draft.overview_for or keep("overview_for"))  # 更新总览卡时别把标记弄丢

    def _append(self, card: Card, draft: Draft, flags: Flags) -> Path:
        """给已有的卡追加一段（或整体替换），顺手把旧格式升级成新格式。"""
        draft = self._merged(card, draft)
        iso = self.today.isoformat()
        meta = dict(card.meta)
        meta["status"] = self.status_of(card)
        meta["updated"] = iso
        if draft.kind:
            meta["kind"] = draft.kind
        if draft.domain:
            meta["domain"] = draft.domain
        if draft.tags:
            merged = [str(t) for t in meta.get("tags") or []]
            meta["tags"] = merged + [t for t in draft.tags if t not in merged]
        if draft.origin:
            meta["origin"] = draft.origin
        if draft.kind == HOWTO and draft.applies_when:
            meta["applies_when"] = draft.applies_when
        if draft.overview_for:
            meta["overview_for"] = draft.overview_for
        if draft.sensitive:
            meta["sensitive"] = True
        heading = f"# {card.title}"
        body = f"{heading}\n\n{draft.body}\n" if flags.replace else f"{card.body.rstrip()}\n\n## 补充（{iso}）\n\n{draft.body}\n"
        self._write(card.path, fm.render(meta) + "\n" + self._with_related(body, draft.related))
        return card.path

    @fresh_view
    def update(self, ref: str, draft: Draft, flags: Flags | None = None) -> Result:
        flags = replace(flags or Flags(), update=None, supersede=None, new=False)
        draft = normalize_draft(draft)
        card = self.resolve(ref)
        if self.status_of(card) == "历史":
            raise Invalid(f"「{card.title}」是历史卡，请用 --supersede 把它重写成新卡")
        draft = self._merged(card, draft)
        reports, _ = self._evaluate(draft, card_dir=card.path.parent, blocking_duplicates=True,
                                    exclude={card.rel}, title_is_new=False, flags=flags)
        if any(not rep.ok for rep in reports):
            raise Blocked([("", reports)])
        self._append(card, draft, flags)
        return Result(card.rel, gitutil.commit(self.vault, [card.path], f"更新「{card.title}」"), reports)

    def _mark_superseded(self, old: Card, new_path: Path) -> Path:
        meta = dict(old.meta)
        meta["status"] = "历史"
        meta["superseded_by"] = f"[[{new_path.stem}]]"
        meta["updated"] = self.today.isoformat()
        self._write(old.path, fm.render(meta) + "\n" + old.body)
        return old.path

    @fresh_view
    def supersede(self, ref: str, draft: Draft, flags: Flags | None = None) -> Result:
        """把一张旧卡重写成新卡：新卡进卡片目录当候选，旧卡标成历史并指向新卡。"""
        draft = normalize_draft(draft)
        old = self.resolve(ref)
        reports, _ = self._evaluate(draft, card_dir=self.cfg.cards_path, blocking_duplicates=True,
                                    exclude={old.rel}, flags=Flags(sensitive=(flags or Flags()).sensitive))
        if any(not rep.ok for rep in reports):
            raise Blocked([("", reports)])
        result, path = self._place_candidate(draft, reports, source=SOURCE_REWRITE, replaces=old.rel)
        touched = [path, self._mark_superseded(old, path)]
        result.commit = gitutil.commit(self.vault, touched, f"把「{old.title}」重写成「{draft.title}」")
        return result

    @fresh_view
    def transition(self, ref: str, new_status: str) -> Result:
        card = self.resolve(ref)
        current = self.status_of(card)
        if current == "提议":
            raise Invalid("提议请用 kb review --accept 或 --reject 处理")
        if new_status not in ALLOWED.get(current, ()):
            allowed = " / ".join(ALLOWED.get(current, ())) or "无"
            raise Invalid(f"「{card.title}」现在是「{current}」，不能直接转到「{new_status}」（只能转到：{allowed}）")
        style = check_style(card.title, card.body_without_title(), self.cfg.title_max_cjk)
        if new_status in ("候选", "生效中") and not style.ok:
            raise Blocked([("", [style])])
        meta = dict(card.meta)
        meta["status"] = new_status
        meta["updated"] = self.today.isoformat()
        if new_status == "存疑":
            meta["previous"] = current
        elif current == "存疑":
            meta.pop("previous", None)
        self._write(card.path, fm.render(meta) + "\n" + card.body)
        return Result(card.rel, gitutil.commit(self.vault, [card.path], f"把「{card.title}」{_ACTION[(current, new_status)]}"), [])

    @fresh_view
    def restore_target(self, ref: str) -> str:
        card = self.resolve(ref)
        previous = str(card.meta.get("previous") or "")
        return previous if self.status_of(card) == "存疑" and previous in ("候选", "生效中") else "候选"

    @fresh_view
    def mark_valid(self, ref: str, origin: dict | None = None) -> Result:
        """记一次「用过且有效」。转正的判断依据之一。只有候选卡和生效中的卡能记。"""
        card = self.resolve(ref)
        status = self.status_of(card)
        if status == "提议":
            raise Invalid(f"「{card.title}」还是一条提议，没被用过，谈不上有效。先收下它：kb review --accept")
        if status == "历史":
            raise Invalid(f"「{card.title}」已经是历史卡，不再记有效。内容还适用的话先恢复：kb restore")
        meta = dict(card.meta)
        meta["valid_count"] = int(meta.get("valid_count") or 0) + 1
        meta["last_valid"] = self.today.isoformat()
        if origin:
            meta["valid_origin"] = origin
        self._write(card.path, fm.render(meta) + "\n" + card.body)
        return Result(card.rel, gitutil.commit(self.vault, [card.path], f"「{card.title}」记一次有效"), [])

    @fresh_view
    def check(self, ref: str) -> list[Report]:
        """对已有的卡跑四项检查，只读。"""
        card = self.resolve(ref)
        reports, _ = self._evaluate(draft_from_card(card), card_dir=card.path.parent, blocking_duplicates=True, exclude={card.rel})
        return reports

    # ---------------------------------------------------------------- 晋升为技能

    def promotion_blockers(self, card: Card) -> list[str]:
        """这张卡离「够格晋升为技能」还差什么。全空表示够格。"""
        reasons = []
        kind = str(card.meta.get("kind") or "").strip()
        status = self.status_of(card)
        count = int(card.meta.get("valid_count") or 0)
        if kind != HOWTO:
            reasons.append(f"知识性质是「{kind or '未填写'}」，只有「做法」卡才能晋升")
        if status != "生效中":
            reasons.append(f"状态是「{status}」，要「生效中」才能晋升")
        if count < PROMOTE_MIN_VALID:
            reasons.append(f"被验证有效 {count} 次，不足 {PROMOTE_MIN_VALID} 次")
        if card.meta.get("promoted_to"):
            reasons.append(f"已经晋升过，技能在 {card.meta['promoted_to']}，不再重复生成")
        return reasons

    @fresh_view
    def promotion_candidates(self) -> list[Card]:
        """够格晋升为技能、还没晋升过的做法卡。"""
        return [card for card in self.cards() if not self.promotion_blockers(card)]

    @fresh_view
    def promotion_count(self) -> int:
        return len(self.promotion_candidates())

    def _skill_text(self, card: Card) -> str:
        """技能文件的内容，全部来自这张卡：适用条件、步骤、已知坑，一字不编。"""
        applies = str(card.meta.get("applies_when") or "").strip()
        when = applies or card.summary()
        sections = self._split_sections(card.body_without_title())
        pitfalls = [(head, text) for head, text in sections if any(hint in head for hint in PITFALL_HINTS)]
        steps = card.body_without_title().rstrip()
        if pitfalls:
            kept = card.body_without_title()
            for head, text in pitfalls:
                kept = kept.replace(f"## {head}\n\n{text}".rstrip(), "").rstrip()
            steps = kept.rstrip()
        meta = {"name": safe_filename(card.title), "description": f"什么时候用：{when}"}
        lines = [fm.render(meta), f"# {card.title}", "", "## 适用条件", "", when, "", "## 步骤", "", steps or "（这张卡没有写具体步骤。）"]
        lines += ["", "## 已知坑", ""]
        if pitfalls:
            for head, text in pitfalls:
                lines += [f"### {head}", "", text, ""]
        else:
            lines += ["这张卡里没有记录已知的坑。", ""]
        lines += ["## 出处", "", f"做法卡：[[{card.path.stem}]]（{self.today.isoformat()} 晋升）", ""]
        return "\n".join(lines)

    @staticmethod
    def _split_sections(body: str) -> list[tuple[str, str]]:
        """把正文按二级标题切成（小节名，小节正文）。"""
        out = []
        for part in re.split(r"(?m)^##[ \t]+", body)[1:]:
            head, _, text = part.partition("\n")
            out.append((head.strip().rstrip("#").strip(), text.strip("\n")))
        return out

    @fresh_view
    def promote_to_skill(self, ref: str) -> Result:
        """把一张够格的做法卡生成技能文件，并在卡上记 promoted_to。

        人明确点头后才调这个（命令行 kb skill / MCP promote_skill）。
        """
        card = self.resolve(ref)
        blockers = self.promotion_blockers(card)
        if blockers:
            raise Invalid(f"「{card.title}」还不能晋升为技能：" + "；".join(blockers))
        skill_rel = f"{SKILLS_DIRNAME}/{safe_filename(card.title)}/SKILL.md"
        skill_path = self.vault / skill_rel
        if skill_path.exists():
            # 卡上没记 promoted_to 但文件已在：多半是手动建过或上次晋升没写完，不安全覆盖。
            raise Invalid(f"技能文件已经存在：{skill_rel}。请先确认它是不是这张卡的技能，再手动处理")
        self._write(skill_path, self._skill_text(card))
        meta = dict(card.meta)
        meta["promoted_to"] = skill_rel
        meta["updated"] = self.today.isoformat()
        self._write(card.path, fm.render(meta) + "\n" + card.body)
        return Result(skill_rel, gitutil.commit(self.vault, [skill_path, card.path], f"把做法卡「{card.title}」晋升为技能"), [])
