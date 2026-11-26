"""一张卡片 = 前言属性 + 正文（一级标题 + 小节）。

读是宽容的：vault 里有大量旧笔记，格式五花八门，能读多少读多少。
这里只回答「这张卡是什么、状态是什么、引用了哪些附件」，不做任何判断。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from . import frontmatter as fm
from .config import CARD_STATES, Config

TITLE_RE = re.compile(r"^#[ \t]+(.+?)[ \t]*$", re.M)
HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$", re.M)
MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+\"([^\"]*)\")?\s*\)")
MD_LINK_RE = re.compile(r"(?<!!)\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+\"([^\"]*)\")?\s*\)")
EMBED_RE = re.compile(r"!\[\[([^\]]+?)\]\]")
WIKI_RE = re.compile(r"(?<!!)\[\[([^\]]+?)\]\]")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")
DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")
SIZE_RE = re.compile(r"^\d+(?:x\d+)?$")
NOTE_SUFFIXES = (".md", ".markdown")
IMAGE_EXT = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp"})

_BAD_NAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_NAMES = frozenset({"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))})


@dataclass
class Attachment:
    target: str    # 原始链接目标，未做任何解析
    caption: str   # 图片说明；没有就是空串
    kind: str      # image / pdf / other
    line: int      # 在正文里的行号


@dataclass
class Card:
    path: Path
    rel: str       # vault 内的相对路径，统一用正斜杠
    meta: dict
    body: str      # 含一级标题
    warnings: list[str]

    @property
    def title(self) -> str:
        m = TITLE_RE.search(self.body)
        return m.group(1).strip() if m else self.path.stem

    def body_without_title(self) -> str:
        m = TITLE_RE.search(self.body)
        return (self.body[:m.start()] + self.body[m.end():]).lstrip("\n") if m else self.body

    def headings(self) -> list[tuple[int, str]]:
        return [(len(marks), text.strip()) for marks, text in HEADING_RE.findall(self.body)]

    def summary(self, limit: int = 120) -> str:
        """正文里第一句有内容的话（跳过标题、列表符号、空行）。"""
        for line in self.body_without_title().splitlines():
            text = line.strip().lstrip("-*>#| ").strip()
            if text and not line.lstrip().startswith(("#", "|", "```", "---")):
                return text if len(text) <= limit else text[:limit - 1] + "…"
        return ""

    def attachments(self) -> list[Attachment]:
        return parse_attachments(self.body)

    def render(self) -> str:
        return fm.render(self.meta) + "\n" + self.body


def relpath(path: Path, vault: Path) -> str:
    try:
        return PurePosixPath(Path(path).resolve().relative_to(Path(vault).resolve())).as_posix()
    except ValueError:
        return PurePosixPath(Path(path).as_posix()).as_posix()


def read_card(path: Path, vault: Path) -> Card:
    doc = fm.parse(Path(path).read_text(encoding="utf-8-sig", errors="replace"))
    return Card(path=Path(path), rel=relpath(path, vault), meta=doc.meta, body=doc.body, warnings=doc.warnings)


def canonical_status(meta: dict, rel: str, cfg: Config) -> str:
    """卡片的新状态。优先级：卡片自己写的新状态 > 旧状态映射 > 候选。

    「提议」只存在于收件箱里；出现在别处时按候选对待。

    位于哪个目录不决定状态。旧快捕卡一开始也按候选对待，因为其中很多是还在用的知识；
    真正成为历史只有两条路：被明确归档，或者被新卡重写取代（那时卡片自己会写着「历史」）。
    """
    raw = str(meta.get("status") or "").strip()
    if raw in CARD_STATES:
        return raw
    if raw in cfg.legacy_status:
        return cfg.legacy_status[raw]
    return "候选"


def is_managed(meta: dict) -> bool:
    """是否是本程序写入的新格式卡片。"""
    return "kind" in meta and "domain" in meta


def kind_of(name: str) -> str:
    ext = PurePosixPath(name.lower()).suffix
    if ext == ".pdf":
        return "pdf"
    if ext in IMAGE_EXT:
        return "image"
    return "other"


def _external(target: str) -> bool:
    return bool(SCHEME_RE.match(target)) and not DRIVE_RE.match(target)


def _split_wiki(target: str) -> tuple[str, str]:
    """`name|300` 是尺寸，`name|说明文字` 才是说明。"""
    name = target.split("#", 1)[0].strip()
    parts = name.split("|", 1)
    alias = parts[1].strip() if len(parts) > 1 else ""
    if SIZE_RE.fullmatch(alias):
        alias = ""
    return parts[0].strip(), alias


def parse_attachments(body: str) -> list[Attachment]:
    found: list[tuple[int, Attachment]] = []

    def add(pos: int, target: str, caption: str, kind: str) -> None:
        found.append((pos, Attachment(target, caption.strip(), kind, body.count("\n", 0, pos) + 1)))

    for m in MD_IMAGE_RE.finditer(body):
        if _external(m.group(2)):
            continue
        add(m.start(), m.group(2), m.group(1) or m.group(3) or "", "image")
    for m in EMBED_RE.finditer(body):
        name, alias = _split_wiki(m.group(1))
        if name and not _external(name) and not name.lower().endswith(NOTE_SUFFIXES):
            add(m.start(), name, alias, kind_of(name))
    for m in MD_LINK_RE.finditer(body):
        target = m.group(2)
        bare = target.split("#", 1)[0]
        if not bare or _external(target):
            continue
        # `手册.pdf#page=2` 指向文件：去掉锚点后仍算附件。
        # `笔记#小节` 指向另一张卡的位置：笔记链接可以不带 .md 后缀，带锚点就整个忽略。
        if "#" in target and not bare.lower().endswith(NOTE_SUFFIXES) and "." not in PurePosixPath(bare).name:
            continue
        if bare.lower().endswith(NOTE_SUFFIXES):
            continue
        add(m.start(), bare, (m.group(1) or m.group(3) or "") if kind_of(bare) == "image" else "", kind_of(bare))
    for m in WIKI_RE.finditer(body):
        name, alias = _split_wiki(m.group(1))
        if name and not _external(name) and not name.lower().endswith(NOTE_SUFFIXES):
            add(m.start(), name, alias if kind_of(name) == "image" else "", kind_of(name))
    found.sort(key=lambda x: x[0])
    return [att for _, att in found]


def safe_filename(name: str, max_len: int = 80) -> str:
    """标题 → 能当文件名的文本。去掉文件名不允许的字符，收尾的点和空格去掉，避开保留名。"""
    text = _BAD_NAME_CHARS.sub("", name)
    text = re.sub(r"\s+", " ", text).strip()
    text = text[:max_len].rstrip(". ") or "未命名"
    if text.upper() in _RESERVED_NAMES:
        text = "_" + text
    return text


def card_filename(date_iso: str, title: str) -> str:
    return f"{date_iso}_{safe_filename(title)}.md"
