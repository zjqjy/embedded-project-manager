"""入库前的四项检查：文体、敏感、重复、附件。

每项返回一份 Report：errors 会拦住写入，warnings 只是提示。
规则来自 S23-A 的实测（见 s23-a-report.md 第三节），能用程序算的才进来。
"""
from __future__ import annotations

import functools
import re
from dataclasses import dataclass, field
from pathlib import Path

from rapidfuzz import fuzz

from . import frontmatter as fm
from .card import HEADING_RE, Attachment

CLAUSE_RE = re.compile(r"[：:，,；;]")
TEMPLATE_HEADINGS = frozenset({
    "现象", "根因", "解法", "注意", "决定", "为什么", "影响范围", "被否掉的备选",
    "目标", "当前进展", "待办", "已踩的坑",
})
DASH = "——"


@dataclass
class Report:
    name: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict:
        return {"name": self.name, "ok": self.ok, "errors": list(self.errors), "warnings": list(self.warnings)}


def format_reports(reports: list[Report]) -> str:
    lines: list[str] = []
    for rep in reports:
        mark = "✓" if rep.ok else "✗"
        lines.append(f"{mark} {rep.name}")
        for e in rep.errors:
            lines.append(f"   拦截  {e}")
        for w in rep.warnings:
            lines.append(f"   提示  {w}")
    return "\n".join(lines)


def summarize(rep: Report) -> str:
    if rep.errors:
        return f"✗ {rep.name}"
    return f"⚠ {rep.name}" if rep.warnings else f"✓ {rep.name}"


# ---------------------------------------------------------------- 文体

def _norm_heading(text: str) -> str:
    text = re.sub(r"^\d+[.、)]\s*", "", text.strip())
    return text.rstrip("：:，,；; ").strip()


def check_style(title: str, body: str, max_cjk: int = 25, title_is_new: bool = True) -> Report:
    """标题只写对象、结论放进第一行；小节按内容起名。

    title_is_new=False 时（给旧卡补充内容、标题没动），标题的问题降为提示，不拦。
    """
    rep = Report("文体")
    title = (title or "").strip()
    if not title:
        rep.errors.append("缺少标题")
    else:
        problems = []
        clause = CLAUSE_RE.search(title)
        if clause and len(title[clause.end():].strip()) >= 6:
            problems.append(f"标题含多个分句：「{title}」")
        count = fm.cjk_len(title)
        if count > max_cjk:
            problems.append(f"标题 {count} 个汉字，超过 {max_cjk}：「{title}」")
        if problems:
            target = rep.errors if title_is_new else rep.warnings
            target.extend(p + "。标题只写对象，结论放进第一行" for p in problems)

    templated = [h for h in (_norm_heading(text) for marks, text in HEADING_RE.findall(body) if len(marks) in (2, 3)) if h in TEMPLATE_HEADINGS]
    if len(templated) >= 3:
        rep.errors.append(f"小节是固定模板（{'、'.join(templated)}））。按内容给小节起名")
    dashes = body.count(DASH)
    if dashes:
        rep.warnings.append(f"破折号 {dashes} 处：建议改成逗号或拆句")
    return rep


# ---------------------------------------------------------------- 敏感

_PATTERNS: tuple[tuple[str, str], ...] = (
    ("私钥", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("访问令牌", r"\b(?:sk|pk|rk|tok|hf|glpat|github_pat)[-_][A-Za-z0-9_\-]{16,}"),
    ("云密钥", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_\-]{30,}"),
    ("JWT", r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),
    ("IP 地址", r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])"),
)
_SAFE_IPS = frozenset({"127.0.0.1", "0.0.0.0", "255.255.255.255"})
_ASSIGN_RE = re.compile(r"(密码|口令|密钥|秘钥|passw(?:or)?d|pwd|secret|token|api[_-]?key)", re.I)
_AFTER_ASSIGN_RE = re.compile(r"\s*(?:[:=：|]|为|是)\s*\|?\s*([A-Za-z0-9_\-!@#$%^&*./+=?~]{6,})")


@functools.lru_cache(maxsize=8)
def _compiled(extra: tuple[str, ...]) -> tuple[tuple[str, re.Pattern], ...]:
    out = []
    for name, pattern in _PATTERNS:
        out.append((name, re.compile(pattern)))
    for pattern in extra:
        out.append(("自定义规则", re.compile(pattern)))
    return tuple(out)


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _mask(fragment: str) -> str:
    return fragment[:6] + "…" if len(fragment) > 6 else fragment[:2] + "…"


def check_sensitive(text: str, extra_patterns: tuple[str, ...] = ()) -> Report:
    """密钥、令牌、密码赋值、IP 地址。extra_patterns 是配置里追加的正则。

    命中不是禁止保存：敏感内容可以留在库里，但必须打标（--sensitive），之后不送任何云端处理。
    宁可多报：报错的后果只是多打一个标，漏报的后果是敏感内容被送出去。
    """
    rep = Report("敏感")
    hits: list[str] = []
    for name, rx in _compiled(tuple(extra_patterns)):
        for m in rx.finditer(text):
            if m.group(0) in _SAFE_IPS:
                continue
            hits.append(f"第 {_line_of(text, m.start())} 行疑似{name}：{_mask(m.group(0))}")
    for m in _ASSIGN_RE.finditer(text):
        after = _AFTER_ASSIGN_RE.match(text, m.end())
        if after:
            hits.append(f"第 {_line_of(text, m.start())} 行疑似密码或密钥：{m.group(1)} {_mask(after.group(1))}")
    if hits:
        rep.errors.extend(hits)
        rep.errors.append("确认要保存请加 --sensitive：卡片会标 sensitive: true，不送任何云端处理")
    return rep


# ---------------------------------------------------------------- 重复

_ASCII_RE = re.compile(r"[a-z0-9][a-z0-9_+.\-]*")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]+")
_DATE_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_")
_STRIP_RE = re.compile(r"[^0-9a-z\u4e00-\u9fff]")


def _tokens(text: str) -> list[str]:
    low = text.lower()
    tokens = _ASCII_RE.findall(low)
    for run in _CJK_RE.findall(low):
        tokens += [run[i:i + 2] for i in range(len(run) - 1)]
    return tokens


def _norm(text: str) -> str:
    return _STRIP_RE.sub("", text.lower())


class Duplicates:
    """和现有卡比标题。标题差不多、或一个标题的词全在另一个里，就算讲同一件事。"""

    def __init__(self, items, exclude=()):
        self._items: list[tuple[str, set[tuple[str, str]]]] = []
        exclude = set(exclude)
        for rel, title, stem in items:
            if rel in exclude:
                continue
            stem = _DATE_PREFIX_RE.sub("", stem or "")
            forms = {(_norm(t), " ".join(_tokens(t))) for t in (title, stem) if t}
            if forms:
                self._items.append((rel, forms))

    def find(self, title: str, threshold: int = 90, limit: int = 5) -> list[tuple[str, int]]:
        want_norm, want_tokens = _norm(title), " ".join(_tokens(title))
        out = []
        for rel, forms in self._items:
            best = 0
            for other_norm, other_tokens in forms:
                score = fuzz.ratio(want_norm, other_norm)
                if min(len(want_tokens.split()), len(other_tokens.split())) >= 3:
                    score = max(score, fuzz.token_set_ratio(want_tokens, other_tokens))
                best = max(best, score)
            if best >= threshold:
                out.append((rel, round(best)))
        out.sort(key=lambda x: (-x[1], x[0]))
        return out[:limit]


def duplicate_report(matches: list[tuple[str, int]], blocking: bool) -> Report:
    rep = Report("重复")
    if not matches:
        return rep
    listed = "；".join(f"{rel}（{score}）" for rel, score in matches)
    if blocking:
        rep.errors.append(f"和现有卡讲的是同一件事：{listed}")
        rep.errors.append("要更新那张卡用 --update <卡>；是旧卡重写用 --supersede <卡>；确认是另一件事用 --new")
    else:
        rep.warnings.append(f"疑似和现有卡重复（收入时需处理）：{listed}")
    return rep


# ---------------------------------------------------------------- 附件

_MIN_PDF_TEXT = 30


@functools.lru_cache(maxsize=64)
def _pdf_text_length(path_str: str, mtime_ns: int, size: int) -> int | None:
    try:
        from pypdf import PdfReader  # 只在真有 PDF 时才加载
        reader = PdfReader(path_str)
        text = "".join((page.extract_text() or "") for page in reader.pages[:20])
        return len(re.sub(r"\s", "", text))
    except Exception:
        return None


def pdf_text_length(path: Path) -> int | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return _pdf_text_length(str(path), stat.st_mtime_ns, stat.st_size)


def check_attachments(attachments: list[Attachment], resolve) -> Report:
    """图片必须有说明；PDF 必须有文字层；本机找不到的附件只提示（可能没同步过来）。"""
    rep = Report("附件")
    for att in attachments:
        if att.kind == "image" and not att.caption:
            rep.errors.append(f"第 {att.line} 行图片缺说明：{att.target}。写成 ![说明](路径)")
        path = resolve(att.target)
        if path is None or not path.is_file():
            rep.warnings.append(f"本机找不到附件：{att.target}（可能尚未同步）")
            continue
        if att.kind == "pdf":
            length = pdf_text_length(path)
            if length is None:
                rep.errors.append(f"PDF 读不出：{att.target}")
            elif length < _MIN_PDF_TEXT:
                rep.errors.append(f"PDF 没有文字层（扫描件）：{att.target}。需要 OCR，或在正文写文字摘要")
    return rep
