"""四项检查：每一项都要能拦住它负责的问题，也不误伤正常内容。"""
from __future__ import annotations

from pathlib import Path

import pytest

import kb.checks as checks
from kb.card import parse_attachments
from conftest import make_pdf

SENTENCE_TITLE = "笔记本合盖后 RustDesk 远程白屏：内屏被禁用，用 RustDesk 虚拟显示器或 HDMI 诱骗器解决"
GOOD_BODY = "内屏被禁用后，远程会话拿不到可渲染的显示器。\n\n## 怎么判断\n\n设备管理器里内屏显示已禁用。\n"


# ---------------------------------------------------------------- 文体

def test_style_passes_a_clean_card():
    rep = checks.check_style("笔记本合盖后远程白屏", GOOD_BODY)
    assert rep.ok and rep.warnings == []


def test_style_blocks_sentence_titles():
    rep = checks.check_style(SENTENCE_TITLE, GOOD_BODY)
    assert any("标题含多个分句" in e for e in rep.errors)
    assert any("个汉字" in e for e in rep.errors)  # 这条标题同时超长
    assert checks.check_style("", GOOD_BODY).errors == ["缺少标题"]


def test_style_counts_only_han_and_tolerates_short_subtitles():
    assert checks.check_style("GLM Coding Plan Key 走错端点报 1113", GOOD_BODY).ok
    assert checks.check_style("Vaultwarden 自建密码库速查", GOOD_BODY).ok


def test_style_blocks_template_skeleton_but_not_content_headings():
    templated = "## 现象\n\nx\n\n## 根因\n\ny\n\n## 解法\n\nz\n\n## 注意\n\nw\n"
    assert "固定模板" in checks.check_style("白屏", templated).errors[0]
    # 四个里只改掉一个不够：三个及以上仍然是模板
    assert "固定模板" in checks.check_style("白屏", templated.replace("## 根因", "## 合盖后内屏被禁用")).errors[0]
    # 改掉两个就过了：小节名已经和内容挂钩
    fixed = templated.replace("## 根因", "## 合盖后内屏被禁用").replace("## 解法", "## 开虚拟显示器")
    assert checks.check_style("白屏", fixed).ok
    assert checks.check_style("白屏", "### 现象\n\nx\n\n### 根因\n\ny\n").ok  # 只有两个，不够成模板


def test_style_dash_is_only_a_warning_and_old_titles_downgrade():
    rep = checks.check_style("白屏", GOOD_BODY + "\n\n结论——内屏被禁用——改用虚拟显示器。\n")
    assert rep.ok and "破折号 2 处" in rep.warnings[0]
    rep = checks.check_style(SENTENCE_TITLE, GOOD_BODY, title_is_new=False)
    assert rep.ok and any("标题含多个分句" in w for w in rep.warnings)


# ---------------------------------------------------------------- 敏感

@pytest.mark.parametrize("text,name", [
    ("服务器是 203.0.113.10，端口 6000", "IP 地址"),
    ("-----BEGIN RSA PRIVATE KEY-----\nMIIE", "私钥"),
    ("export KEY=sk-abcdefghijklmnopqrstuvwxyz0123", "访问令牌"),
    ("管理员密码 | 1GXyfYr1（首次登录后建议改密）", "密码或密钥"),
    ("api_key：AKIAIOSFODNN7EXAMPLE", "云密钥"),
])
def test_sensitive_flags_secrets(text, name):
    rep = checks.check_sensitive(text)
    assert not rep.ok and any(name in e for e in rep.errors)
    assert "--sensitive" in rep.errors[-1]
    assert "1GXyfYr1" not in "".join(rep.errors)  # 不原样回显


@pytest.mark.parametrize("text", [
    "本地回环 127.0.0.1 和 0.0.0.0 不算",
    "Vaultwarden 自建密码库速查",
    "密码管理器登录一直失败",
    "版本号 v1.2.3.4 不算 IP",
    "Tailscale 组网后延迟 48ms",
    "3.54 亿 token，全部落盘",
])
def test_sensitive_leaves_ordinary_text_alone(text):
    assert checks.check_sensitive(text).ok


def test_sensitive_extra_pattern_from_config():
    rep = checks.check_sensitive("工号是 E12345", extra_patterns=[r"\bE\d{5}\b"])
    assert any("自定义规则" in e for e in rep.errors)


# ---------------------------------------------------------------- 重复

ITEMS = [
    ("30_方法论/2026-10-31_a.md", "笔记本合盖后 RustDesk 远程白屏：内屏被禁用，用虚拟显示器解决", "2026-10-31_a"),
    ("08_快捕/2026-11-05_b.md", "ESP32 环境搭建", "2026-11-05_b"),
    ("30_方法论/c.md", "阿里云轻量服务器初始化指南", "c"),
]


def test_duplicate_finds_rewrites_and_reordering():
    dups = checks.Duplicates(ITEMS)
    hits = dict(dups.find("笔记本合盖后远程白屏"))
    assert "30_方法论/2026-10-31_a.md" in hits and hits["30_方法论/2026-10-31_a.md"] >= 90
    assert dups.find("轻量服务器初始化指南阿里云")            # 词序打乱也能认出


def test_duplicate_ignores_generic_and_unrelated_titles():
    dups = checks.Duplicates(ITEMS)
    assert dups.find("ESP32") == []                           # 太泛，不算重复
    assert dups.find("QQ 机器人框架选型") == []
    assert dups.find("ESP32 蓝牙配网") == []


def test_duplicate_honours_exclude_and_threshold():
    dups = checks.Duplicates(ITEMS, exclude={"08_快捕/2026-11-05_b.md"})
    assert dups.find("ESP32 环境搭建") == []
    assert len(checks.Duplicates(ITEMS).find("ESP32 环境搭建", limit=1)) == 1


def test_duplicate_report_modes():
    blocking = checks.duplicate_report([("a.md", 97)], blocking=True)
    assert not blocking.ok and "--update" in blocking.errors[-1] and "--supersede" in blocking.errors[-1] and "--new" in blocking.errors[-1]
    advisory = checks.duplicate_report([("a.md", 97)], blocking=False)
    assert advisory.ok and advisory.warnings
    assert checks.duplicate_report([], blocking=True).ok


# ---------------------------------------------------------------- 附件

def resolver_for(root: Path):
    def resolve(target: str) -> Path | None:
        path = root / target
        return path if path.is_file() else None
    return resolve


def test_attachments_require_image_captions(vault: Path):
    body = "![报错截图](assets/a.png)\n![](assets/b.png)\n![[c.png|维恩图]]\n![[d.png|300]]\n"
    atts = parse_attachments(body)
    (vault / "assets").mkdir()
    for name in "a.png", "b.png", "c.png", "d.png":
        (vault / "assets" / name).write_bytes(b"\x89PNG fake")
    rep = checks.check_attachments(atts, resolver_for(vault))
    missing = [e for e in rep.errors if "缺说明" in e]
    assert len(missing) == 2 and any("assets/b.png" in e for e in missing) and any("d.png" in e for e in missing)
    assert "第 2 行" in missing[0]


def test_attachments_block_scanned_pdf_without_text_layer(vault: Path):
    make_pdf(vault / "assets" / "scanned.pdf")
    make_pdf(vault / "assets" / "real.pdf", "This is a test document with enough words to pass the threshold check.")
    resolve = resolver_for(vault)
    att = lambda name: parse_attachments(f"[手册](assets/{name})")
    scanned = checks.check_attachments(att("scanned.pdf"), resolve)
    assert not scanned.ok and "没有文字层" in scanned.errors[0]
    good = checks.check_attachments(att("real.pdf"), resolve)
    assert good.ok, good.errors


def test_attachments_missing_file_is_only_a_warning(vault: Path):
    rep = checks.check_attachments(parse_attachments("[手册](assets/elsewhere.pdf)"), resolver_for(vault))
    assert rep.ok and "可能尚未同步" in rep.warnings[0]


def test_format_and_summarize():
    reports = [checks.Report("文体", errors=["x"]), checks.Report("敏感", warnings=["y"]), checks.Report("附件")]
    text = checks.format_reports(reports)
    assert "✗ 文体\n   拦截  x\n✓ 敏感\n   提示  y\n✓ 附件" in text
    assert [checks.summarize(r) for r in reports] == ["✗ 文体", "⚠ 敏感", "✓ 附件"]
