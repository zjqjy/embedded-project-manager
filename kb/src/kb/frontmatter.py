"""前言元数据（frontmatter）的读取与写出。

两个方向的要求不同：

- 读：宽容。vault 里有大量标准 YAML 写法的旧笔记（行内注释、带空格的列表、日期值），
  读取要尽可能正确，读不懂的行跳过而不是报错。
- 写：严格且稳定。本程序只写一种方言——一层键值；标量直接写；列表用方括号；
  字典用花括号。同一个字典每次写出的文本完全一致，状态变化时 diff 只有一行。

不依赖 YAML 库：写出的一方言由自己保证，读取用一个小解析器覆盖常见写法。
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

DELIM = "---"
_FRONT_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
_CJK = re.compile(r"[\u4e00-\u9fff]")


class Frontmatter:
    """一篇 Markdown = 前言字段 + 正文（正文含一级标题）。"""

    __slots__ = ("meta", "body", "warnings")

    def __init__(self, meta: dict[str, Any], body: str, warnings: list[str] | None = None):
        self.meta: dict[str, Any] = meta
        self.body: str = body
        self.warnings: list[str] = warnings or []

    def get(self, key: str, default: Any = None) -> Any:
        value = self.meta.get(key, default)
        return default if value is None else value

    def render(self) -> str:
        if not self.meta:
            return self.body
        return render(self.meta) + "\n" + self.body


def parse(text: str) -> Frontmatter:
    """把文件文本拆成前言字段和正文。"""
    text = text.replace("\r\n", "\n")
    m = _FRONT_RE.match(text)
    if not m:
        return Frontmatter({}, text)
    meta, warnings = _parse_mapping(m.group(1).split("\n"))
    body = text[m.end():]
    return Frontmatter(meta, body, warnings)


def render(meta: dict[str, Any]) -> str:
    """把字段写成前言块（不含正文，末尾带换行）。"""
    lines = [DELIM]
    for key, value in meta.items():
        lines.append(f"{key}: {render_value(value)}")
    lines.append(DELIM)
    return "\n".join(lines) + "\n"


def render_value(value: Any) -> str:
    """标量、列表、一层字典 → 一行文本。"""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(render_scalar(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {render_scalar(v)}" for k, v in value.items()) + "}"
    return render_scalar(value)


def render_scalar(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    text = str(value)
    if _needs_quotes(text):
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return text


def _needs_quotes(text: str) -> bool:
    """空串、首尾空白、含 YAML 结构字符、或会被读成别的类型（数字、布尔、null）时加引号。

    中文值、英文短语、带空格的标签都不加引号，和 vault 里现有笔记的写法一致。
    """
    if text == "" or text != text.strip():
        return True
    if any(ch in text for ch in ":#[]{},\"'"):
        return True
    # 值会被读成数字、布尔或 null 时要加引号（例如标签恰好叫 123），否则往返后类型会变。
    return not isinstance(_scalar_type(text), str)


# ---------------------------------------------------------------- 读取

def _parse_mapping(lines: list[str]) -> tuple[dict[str, Any], list[str]]:
    """解析一层键值。支持：行内注释、`key: [a, b]`、`key: {a: 1}`、块列表（`- x`）。"""
    fields: dict[str, Any] = {}
    warnings: list[str] = []
    pending_key: str | None = None
    for raw in lines:
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        stripped = line.lstrip()
        if stripped.startswith("- ") and pending_key is not None:
            bucket = fields.get(pending_key)
            if isinstance(bucket, list):
                bucket.append(_parse_scalar(stripped[2:].strip(), warnings))
                continue
        if stripped.startswith(("#", ">", "|", "-", ".",)) and ":" not in stripped:
            warnings.append(f"跳过无法解析的前言行: {stripped[:40]}")
            pending_key = None
            continue
        key, sep, value = stripped.partition(":")
        if not sep or " " in key.rstrip():
            warnings.append(f"跳过无法解析的前言行: {stripped[:40]}")
            pending_key = None
            continue
        key = key.strip()
        value = value.strip()
        if value == "":
            fields[key] = []
            pending_key = key
            continue
        parsed = _parse_scalar(value, warnings)
        fields[key] = parsed
        # 值是列表的键，后面若再跟 `- x` 行，归到同一个键上
        # （旧笔记里出现过「方括号列表后面又跟几行块列表」的写法）。
        pending_key = key if isinstance(parsed, list) else None
        fields[key] = _parse_scalar(value, warnings)
    return fields, warnings


def _parse_scalar(value: str, warnings: list[str]) -> Any:
    value = value.strip()
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        return [_parse_scalar(x, warnings) for x in _split_items(inner)] if inner else []
    if value.startswith("{") and value.endswith("}"):
        inner = value[1:-1].strip()
        out: dict[str, Any] = {}
        if inner:
            for item in _split_items(inner):
                k, sep, v = item.partition(":")
                if sep:
                    out[k.strip()] = _parse_scalar(v.strip(), warnings)
        return out
    # 行内注释：`status: 快捕          # 快捕 / 待确认`。引号内的 # 不算。
    value = _strip_inline_comment(value)
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        inner = value[1:-1]
        return inner.replace('\\"', '"').replace("\\\\", "\\") if value[0] == '"' else inner
    return _scalar_type(value)


def _strip_inline_comment(value: str) -> str:
    quote: str | None = None
    for i, ch in enumerate(value):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or value[i - 1] in " \t"):
            return value[:i].rstrip()
    return value


def _scalar_type(text: str) -> Any:
    """把裸文本转成它本来的类型；日期保持字符串（旧笔记的 created 是 YYYY-MM-DD）。"""
    low = text.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "~"):
        return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d+", text):
        return float(text)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return text  # 日期按字符串保存，避免变成日期对象
    return text


def _split_items(inner: str) -> list[str]:
    """按逗号切分，忽略引号内的逗号。"""
    items: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    depth = 0
    for ch in inner:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
            buf.append(ch)
        elif ch in "[{":
            depth += 1
            buf.append(ch)
        elif ch in "]}":
            depth -= 1
            buf.append(ch)
        elif ch == "," and depth == 0:
            items.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    last = "".join(buf).strip()
    if last:
        items.append(last)
    return [x for x in items if x]


def cjk_len(text: str) -> int:
    """标题长度只数汉字（英文术语和型号不算，它们本来就长）。"""
    return len(_CJK.findall(text))
