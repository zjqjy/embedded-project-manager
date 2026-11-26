"""卡片：标题、状态判定、附件解析、文件名。"""
from __future__ import annotations

from pathlib import Path

import kb.card as card
from kb import config
from kb.config import Config

TEXT = """---
type: 快捕
status: 快捕
tags: [a]
---

# 合盖后远程白屏

内屏被禁用后远程会话拿不到显示器。

## 相关

- [[别的卡]]
"""


def card_at(vault: Path, rel: str, text: str) -> card.Card:
    path = vault / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return card.read_card(path, vault)


def test_title_summary_headings(vault: Path):
    c = card_at(vault, "08_快捕/2026-10-31_x.md", TEXT)
    assert c.title == "合盖后远程白屏"
    assert c.rel == "08_快捕/2026-10-31_x.md"
    assert c.summary() == "内屏被禁用后远程会话拿不到显示器。"
    assert c.headings() == [(1, "合盖后远程白屏"), (2, "相关")]  # 一级标题也是标题
    assert "内屏被禁用" in c.body_without_title() and "# 合盖后远程白屏" not in c.body_without_title()
    no_title = card_at(vault, "08_快捕/只有文件名.md", "没有标题的正文")
    assert no_title.title == "只有文件名"


def test_status_precedence(vault: Path):
    cfg = config.load(vault)
    old_capture = card_at(vault, "08_快捕/a.md", TEXT)
    assert card.canonical_status(old_capture.meta, old_capture.rel, cfg) == "候选"   # 旧快捕卡：还在用，按候选
    explicit = card_at(vault, "08_快捕/b.md", TEXT.replace("status: 快捕", "status: 生效中"))
    assert card.canonical_status(explicit.meta, explicit.rel, cfg) == "生效中"     # 自己写了新状态，优先
    archived = card_at(vault, "08_快捕/e.md", TEXT.replace("status: 快捕", "status: 历史"))
    assert card.canonical_status(archived.meta, archived.rel, cfg) == "历史"       # 明确归档过才是历史
    legacy = card_at(vault, "30_方法论/c.md", TEXT.replace("status: 快捕", "status: 沉淀"))
    assert card.canonical_status(legacy.meta, legacy.rel, cfg) == "生效中"        # 旧状态映射
    blank = card_at(vault, "30_方法论/d.md", "---\ntype: 资料\n---\n# 无状态\n")
    assert card.canonical_status(blank.meta, blank.rel, cfg) == "候选"            # 没写状态
    # 目录不决定状态：同一张卡放在哪里都一样
    elsewhere = card_at(vault, "30_方法论/same.md", TEXT)
    assert card.canonical_status(elsewhere.meta, elsewhere.rel, cfg) == "候选"
    assert card.canonical_status({}, "08_快捕/x.md", cfg) == card.canonical_status({}, "30_方法论/x.md", cfg)
    assert not card.is_managed(blank.meta) and not card.is_managed(legacy.meta)
    assert card.is_managed({"kind": "事实", "domain": "运维"})


def test_attachment_parsing():
    body = "\n".join([
        "# 标题",
        "![报错截图](assets/err.png)",
        "![](assets/no-alt.png)",
        '![](assets/with-title.png "用标题当说明")',
        "![缩略图](assets/size.png)",
        "![[embed.png|300]]",
        "![[embed2.png|维恩图说明]]",
        "[手册](docs/芯片手册.pdf)",
        "[手册第二页](docs/芯片手册.pdf#page=2)",
        "[另一张卡](other.md)",
        "[[附件.pdf]]",
        "[外链](https://example.com/a.png)",
        "[锚点](#标题)",
        "[笔记的小节](note#小节)",
        "![本地图](D:\\pics\\shot.png)",
    ])
    atts = card.parse_attachments(body)
    got = [(a.target, a.caption, a.kind) for a in atts]
    assert got == [
        ("assets/err.png", "报错截图", "image"),
        ("assets/no-alt.png", "", "image"),
        ("assets/with-title.png", "用标题当说明", "image"),
        ("assets/size.png", "缩略图", "image"),
        ("embed.png", "", "image"),            # |300 是尺寸，不是说明
        ("embed2.png", "维恩图说明", "image"),
        ("docs/芯片手册.pdf", "", "pdf"),
        ("docs/芯片手册.pdf", "", "pdf"),      # 带页码的链接：去掉锚点后仍是同一个附件
        ("附件.pdf", "", "pdf"),
        ("D:\\pics\\shot.png", "本地图", "image"),
    ]
    assert not any(a.target.startswith("note") for a in atts)  # 指向笔记小节的链接不是附件
    lines = [a.line for a in atts]
    assert lines == sorted(lines) and lines[0] == 2


def test_safe_filename_and_card_name():
    assert card.safe_filename("笔记本合盖后远程白屏") == "笔记本合盖后远程白屏"
    assert card.safe_filename('a:b/c\\d|e?f*g<h>"i') == "abcdefghi"
    assert card.safe_filename("  多余   空白  ") == "多余 空白"
    assert card.safe_filename("...") == "未命名"
    assert card.safe_filename("con") == "_con"
    assert len(card.safe_filename("长" * 200)) == 80
    assert card.card_filename("2026-11-26", "内网穿透") == "2026-11-26_内网穿透.md"


def test_config_history_and_search_dirs(vault: Path):
    cfg = Config(vault=vault, history_dirs=("08_快捕",), index_dirs=("09_知识卡", "08_快捕"))
    assert cfg.is_history("08_快捕/a.md") and cfg.is_history("08_快捕/sub/b.md")
    assert not cfg.is_history("08_快捕2/a.md") and not cfg.is_history("30_方法论/08_快捕.md")
    assert cfg.search_dirs() == ("09_知识卡", "08_快捕")
    assert Config(vault=vault).search_dirs() == (config.DEFAULT_CARDS_DIR, "08_快捕")
