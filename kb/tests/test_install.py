"""kb install 的测试：dry-run 一个文件都不写；--apply 写对位置、可重复、动过的文件有备份。"""
from __future__ import annotations

import contextlib
import io
import json

from kb import cli


def run_install(*args: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(["install", "--pip", "skip", *args])
    return code, out.getvalue()


def test_dry_run_writes_nothing(tmp_path):
    base = tmp_path / "home"
    code, text = run_install("--root-base", str(base))
    assert code == 0
    assert base.exists() is False, "dry-run 不得创建任何目录"
    assert "dry-run" in text
    for name in ("claude", "zcode", "codex", "gemini"):
        assert f"[{name}]" in text
    assert "还差什么" in text and "zcode" in text


def test_apply_writes_everything(tmp_path):
    base = tmp_path / "home"
    # gemini 里预先放一个别的配置项，确认合并只动 kb 自己那项
    gemini_settings = base / ".gemini" / "settings.json"
    gemini_settings.parent.mkdir(parents=True)
    gemini_settings.write_text(json.dumps({"theme": "dark", "mcpServers": {"other": {"command": "x"}}}), encoding="utf-8")
    # codex 里预先放一个别的 MCP 段和一个别的段
    codex_cfg = base / ".codex" / "config.toml"
    codex_cfg.parent.mkdir(parents=True)
    codex_cfg.write_text('[mcp_servers.other]\ncommand = "x"\n\n[profile]\nmodel = "m"\n', encoding="utf-8")
    # claude 里预先放一份旧说明，确认覆盖有备份
    old_skill = base / ".claude" / "skills" / "kb" / "SKILL.md"
    old_skill.parent.mkdir(parents=True)
    old_skill.write_text("old", encoding="utf-8")

    code, text = run_install("--apply", "--root-base", str(base))
    assert code == 0

    for name, dirname in (("claude", ".claude"), ("zcode", ".zcode"), ("codex", ".codex"), ("gemini", ".gemini")):
        skill = base / dirname / "skills" / "kb" / "SKILL.md"
        assert skill.is_file(), f"{name} 的薄说明没写到位"
        assert "kb search" in skill.read_text(encoding="utf-8")

    # Claude Code 的用户级配置是 <主目录>/.claude.json：带点，和 .claude/ 并列。
    # 不带点的 claude.json 它不会读，写了等于没写。
    claude_json = json.loads((base / ".claude.json").read_text(encoding="utf-8"))
    assert claude_json["mcpServers"]["kb"] == {"command": "kb-mcp", "args": []}
    assert (base / "claude.json").exists() is False, "写到了不带点的 claude.json：Claude Code 不读那个文件"

    gemini = json.loads(gemini_settings.read_text(encoding="utf-8"))
    assert gemini["theme"] == "dark" and gemini["mcpServers"]["other"]["command"] == "x"
    assert gemini["mcpServers"]["kb"] == {"command": "kb-mcp", "args": []}

    codex_text = codex_cfg.read_text(encoding="utf-8")
    assert "[mcp_servers.kb]" in codex_text and 'command = "kb-mcp"' in codex_text
    assert "[mcp_servers.other]" in codex_text and "[profile]" in codex_text

    # 覆盖/合并过的文件都有备份
    backups = [p.name for p in base.rglob("*.bak-*")]
    assert any("SKILL.md.bak-" in n for n in backups)
    assert any(n.startswith("settings.json.bak-") for n in backups)
    assert any(n.startswith("config.toml.bak-") for n in backups)


def test_apply_is_idempotent(tmp_path):
    base = tmp_path / "home"
    run_install("--apply", "--root-base", str(base))
    code, text = run_install("--apply", "--root-base", str(base))
    assert code == 0
    assert "覆盖薄说明" in text


def test_reports_old_em_skill_without_deleting(tmp_path):
    base = tmp_path / "home"
    old = base / ".claude" / "skills" / "EM-SKILL"
    old.mkdir(parents=True)
    (old / "SKILL.md").write_text("old", encoding="utf-8")
    code, text = run_install("--root-base", str(base))
    assert code == 0
    assert "EM-SKILL" in text and "不删" in text
    assert (old / "SKILL.md").is_file(), "旧安装副本必须原样保留"


def test_claude_mcp_config_goes_to_the_dotted_file_next_to_the_claude_dir(tmp_path):
    """这个路径错过一次：写成了不带点的 claude.json，Claude Code 不读它，测试也照着错的写，所以没抓到。"""
    from kb.install import claude_user_config

    base = tmp_path / "home"
    root = base / ".claude"
    config = claude_user_config(root)
    assert config.name == ".claude.json", "文件名必须带点"
    assert config.parent == base and config.parent / ".claude" == root, "和 .claude/ 目录并列在主目录下"
    assert config.is_relative_to(base), "路径必须跟着 root 走，不能指到真实的主目录"

    # dry-run 清单里报的路径，和 --apply 真正写的路径，是同一个
    _, text = run_install("--root-base", str(base))
    assert str(config) in text and "claude.json" not in text.replace(".claude.json", "")
    run_install("--apply", "--root-base", str(base))
    assert config.is_file() and (base / "claude.json").exists() is False
