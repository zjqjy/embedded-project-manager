"""命令行：真的从入口走一遍，包括只有入口才会出的问题（参数缺失、序号换算、错误退出码）。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import SRC, commit_count, git
from kb import cli

DRAFT = {"title": "合盖后远程白屏", "body": "内屏被禁用后，远程会话拿不到可渲染的显示器。", "kind": "事实", "domain": "运维"}


import contextlib
import io


def run(vault: Path | None, *args: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    argv = ["--vault", str(vault), *args] if vault is not None else list(args)
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


def draft_file(vault: Path, name: str = "draft.json", **fields) -> str:
    """草稿放在 vault 外面，不然会留在工作区里弄脏它。"""
    path = vault.parent / name
    path.write_text(json.dumps({**DRAFT, **fields}, ensure_ascii=False), encoding="utf-8")
    return str(path)


def test_help_lists_every_command_and_entry_module_runs(tmp_path: Path):
    env = {"PYTHONPATH": str(SRC), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, "-m", "kb", "--help"], capture_output=True, text=True, encoding="utf-8", env=env, cwd=tmp_path)
    assert done.returncode == 0
    for command in ("init", "note", "propose", "review", "show", "promote", "doubt", "restore", "archive", "valid", "check", "status"):
        assert command in done.stdout


def test_without_a_vault_it_says_how_to_give_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(tmp_path)  # 从这里向上找不到任何 .kb/
    monkeypatch.delenv("KB_VAULT", raising=False)
    monkeypatch.setenv("KB_CONFIG", str(tmp_path / "none.toml"))
    code, _, err = run(None, "status")
    assert code == 1 and "找不到 vault" in err and "--vault" in err


def test_init_then_refuses_to_overwrite(vault: Path):
    assert vault.joinpath(".kb", "config.toml").is_file()  # 夹具里已经初始化过
    before = commit_count(vault)
    code, _, err = run(vault, "init")
    assert code == 1 and "已经初始化过" in err and commit_count(vault) == before
    code, out, _ = run(vault, "init", "--force", "--cards-dir", "10_卡片")
    assert code == 0 and "10_卡片" in out and "10_卡片" in vault.joinpath(".kb", "config.toml").read_text(encoding="utf-8")


def test_fresh_vault_has_empty_status(vault: Path):
    code, out, _ = run(vault, "status")
    assert code == 0 and "生效中 0 · 候选 0 · 存疑 0 · 历史 0" in out and "待确认的提议：0 条" in out
    code, out, _ = run(vault, "review")
    assert code == 0 and "没有待确认的提议" in out


def test_note_from_a_json_file_writes_one_card_and_commits(vault: Path):
    before = commit_count(vault)
    code, out, _ = run(vault, "note", "--in", draft_file(vault, tags=["rustdesk"], source="对话快捕"))
    assert code == 0 and "已写入候选卡：09_知识卡/" in out and "合盖后远程白屏.md" in out
    assert commit_count(vault) == before + 1 and git(vault, "status", "--porcelain") == ""
    assert git(vault, "log", "-1", "--format=%s") == "新增知识卡「合盖后远程白屏」"
    code, out, _ = run(vault, "status")
    assert "候选 1" in out


def test_blocked_checks_exit_with_2_and_print_the_rule(vault: Path):
    long = "笔记本合盖后 RustDesk 远程白屏：内屏被禁用，用 RustDesk 虚拟显示器或 HDMI 诱骗器解决"
    code, out, err = run(vault, "note", "--in", draft_file(vault, title=long))
    assert code == 2 and "没有写入" in out and "✗ 文体" in out and "标题含多个分句" in out and err == ""
    code, out, _ = run(vault, "note", "--in", draft_file(vault, body="服务器在 203.0.113.10。"))
    assert code == 2 and "✗ 敏感" in out and "--sensitive" in out
    code, out, _ = run(vault, "note", "--in", draft_file(vault, kind="做法", applies_when=""))
    assert code == 2 and "✗ 格式" in out and "适用条件" in out


def test_duplicate_names_three_ways_out_and_new_creates_a_second_file(vault: Path):
    path = draft_file(vault)
    assert run(vault, "note", "--in", path)[0] == 0
    code, out, _ = run(vault, "note", "--in", path)
    assert code == 2 and "✗ 重复" in out and "--update" in out and "--supersede" in out and "--new" in out
    code, out, _ = run(vault, "note", "--in", path, "--new")
    assert code == 0 and "合盖后远程白屏-2.md" in out


def test_sensitive_is_flagged_only_when_acknowledged(vault: Path):
    path = draft_file(vault, body="服务器在 203.0.113.10，端口 6000。")
    assert run(vault, "note", "--in", path)[0] == 2
    code, out, _ = run(vault, "note", "--in", path, "--sensitive")
    assert code == 0 and "sensitive: true" in vault.joinpath("09_知识卡", "2026-11-26_合盖后远程白屏.md").read_text(encoding="utf-8")


def test_review_lists_then_accepts_and_rejects_by_list_number(vault: Path):
    titles = ("断供的排查顺序", "内网穿透的两种做法", "剪线后面线太长")
    for title in titles:
        assert run(vault, "propose", "--in", draft_file(vault, f"{title}.json", title=title, body="这条提议的内容足够长。"))[0] == 0
    code, out, _ = run(vault, "review")
    assert code == 0 and "待确认的提议 3 条" in out and "预检：✓ 格式  ✓ 文体  ✓ 敏感  ✓ 重复  ✓ 附件" in out
    for title in titles:
        assert f"《{title}》" in out
    assert "kb review --accept 1,2" in out

    before = commit_count(vault)
    code, out, _ = run(vault, "review", "--accept", "1,2", "--reject", "3")
    assert code == 0 and "已丢弃 1 条提议" in out and "已收下 2 条提议" in out
    assert commit_count(vault) == before + 2  # 丢弃一次提交，收下一次提交
    assert sorted(p.name for p in vault.joinpath("09_知识卡").glob("*.md")) == [
        "2026-11-26_内网穿透的两种做法.md", "2026-11-26_断供的排查顺序.md"]
    assert not list(vault.joinpath(".kb", "inbox").glob("p-*.md"))
    assert "AI提议" in vault.joinpath("09_知识卡", "2026-11-26_断供的排查顺序.md").read_text(encoding="utf-8")


def test_review_rejects_a_number_that_is_not_on_the_list(vault: Path):
    assert run(vault, "propose", "--in", draft_file(vault))[0] == 0
    code, _, err = run(vault, "review", "--accept", "5")
    assert code == 1 and "序号 5 不在当前清单里" in err and "现在有 1 条" in err


def test_review_accept_runs_all_checks_and_can_rewrite_or_update(vault: Path):
    vault.joinpath("08_快捕", "old.md").write_text("---\ntype: 快捕\nstatus: 快捕\n---\n# 合盖后远程白屏\n\n旧卡内容。\n", encoding="utf-8")
    git(vault, "add", "-A")
    git(vault, "commit", "-q", "-m", "seed old")
    assert run(vault, "propose", "--in", draft_file(vault))[0] == 0
    code, out, _ = run(vault, "review")
    assert "⚠ 重复" in out  # 提议阶段查重只提示
    code, out, _ = run(vault, "review", "--accept", "1")
    assert code == 2 and "✗ 重复" in out  # 收入时会拦
    code, out, _ = run(vault, "review", "--accept", "1", "--supersede", "old.md")
    assert code == 0 and "已收下 1 条提议" in out
    assert "status: 历史" in vault.joinpath("08_快捕", "old.md").read_text(encoding="utf-8")
    assert "旧卡重写" in vault.joinpath("09_知识卡", "2026-11-26_合盖后远程白屏.md").read_text(encoding="utf-8")

    assert run(vault, "propose", "--in", draft_file(vault, "second.json", title="另一条提议", body="新的内容。"))[0] == 0
    code, out, err = run(vault, "review", "--accept", "1", "--update", "合盖后远程白屏", "--replace")
    assert code == 0, f"收下并更新失败：\n{out}\n{err}"
    text = vault.joinpath("09_知识卡", "2026-11-26_合盖后远程白屏.md").read_text(encoding="utf-8")
    assert "# 合盖后远程白屏" in text and "新的内容。" in text and "内屏被禁用" not in text  # 整体替换


def test_state_transitions_from_the_command_line(vault: Path):
    assert run(vault, "note", "--in", draft_file(vault))[0] == 0
    before = commit_count(vault)
    path = "09_知识卡/2026-11-26_合盖后远程白屏.md"
    for args, message in ((("promote", "合盖后远程白屏"), "转为生效中"), (("doubt", "合盖后远程白屏"), "标记为存疑"),
                          (("restore", "合盖后远程白屏"), "恢复为生效中"), (("archive", "合盖后远程白屏"), "归档为历史")):
        code, out, _ = run(vault, *args)
        assert code == 0 and f"已处理：{path}" in out
        assert message in git(vault, "log", "-1", "--format=%s")
    assert commit_count(vault) == before + 4
    code, _, err = run(vault, "promote", "合盖后远程白屏")
    assert code == 1 and "不能直接转到" in err


def test_valid_is_only_for_cards(vault: Path):
    assert run(vault, "propose", "--in", draft_file(vault))[0] == 0
    proposal_id = next(vault.joinpath(".kb", "inbox").glob("p-*.md")).stem
    code, _, err = run(vault, "valid", proposal_id)
    assert code == 1 and "还是一条提议" in err
    assert run(vault, "review", "--accept", "1")[0] == 0
    code, out, _ = run(vault, "valid", "合盖后远程白屏", "--origin", "project=em,step=S23-C")
    assert code == 0
    text = vault.joinpath("09_知识卡", "2026-11-26_合盖后远程白屏.md").read_text(encoding="utf-8")
    assert "valid_count: 1\n" in text and "valid_origin: {project: em, step: S23-C}\n" in text


def test_a_pending_proposal_does_not_shadow_a_card_with_the_same_title(vault: Path):
    assert run(vault, "note", "--in", draft_file(vault))[0] == 0
    assert run(vault, "propose", "--in", draft_file(vault, "same.json", body="内容不同但标题相同。"))[0] == 0
    code, out, _ = run(vault, "promote", "合盖后远程白屏")
    assert code == 0 and "都叫" not in out


def test_check_show_and_dry_run(vault: Path):
    path = draft_file(vault)
    code, out, _ = run(vault, "note", "--in", path, "--dry-run")
    assert code == 0 and "将写入" in out and "--dry-run" in out and not list(vault.joinpath("09_知识卡").glob("*.md"))
    assert run(vault, "note", "--in", path)[0] == 0
    code, out, _ = run(vault, "check", "合盖后远程白屏")
    assert code == 0 and "全部通过" in out
    code, out, _ = run(vault, "show", "2026-11-26_合盖后远程白屏")
    assert code == 0 and out.startswith("---\naliases: [合盖后远程白屏]") and "# 合盖后远程白屏" in out
    code, out, _ = run(vault, "note", "--in", path, "--dry-run")
    assert code == 2 and "不会写入" in out and "✗ 重复" in out


def test_json_output_is_machine_readable(vault: Path):
    code, out, _ = run(vault, "note", "--in", draft_file(vault), "--json")
    data = json.loads(out)
    assert code == 0 and data["ok"] is True and data["path"].endswith("合盖后远程白屏.md") and data["commit"]
    assert [r["name"] for r in data["reports"]] == ["格式", "文体", "敏感", "重复", "附件"]
    code, out, _ = run(vault, "note", "--in", draft_file(vault), "--json")
    data = json.loads(out)
    assert code == 2 and data["written"] is False and data["blocked"][0]["reports"][3]["ok"] is False
    code, out, _ = run(vault, "status", "--json")
    assert code == 0 and json.loads(out)["counts"]["候选"] == 1


def test_body_can_come_from_a_file_or_the_command_line(vault: Path):
    body_file = vault / "body.md"
    body_file.write_text("# 会被去掉的标题\n\n来自文件的正文。\n", encoding="utf-8")
    code, out, _ = run(vault, "note", "带正文文件的卡", "--kind", "事实", "--domain", "运维", "--body-file", str(body_file))
    assert code == 0
    text = vault.joinpath("09_知识卡", "2026-11-26_带正文文件的卡.md").read_text(encoding="utf-8")
    assert "# 带正文文件的卡\n\n来自文件的正文。" in text and "会被去掉的标题" not in text
    code, _, err = run(vault, "note", "出处写错的卡", "正文。", "--kind", "事实", "--domain", "运维", "--origin", "没有等号")
    assert code == 1 and "key=value" in err


def test_uninitialized_vault_tells_you_to_init(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("KB_CONFIG", str(tmp_path / "none.toml"))
    code, _, err = run(tmp_path, "status")
    assert code == 1 and "还没初始化" in err and "kb init" in err


def test_a_bug_in_kb_is_reported_as_such_instead_of_a_traceback(vault: Path, monkeypatch: pytest.MonkeyPatch):
    def explode(self, *args, **kwargs):
        raise RuntimeError("Boom")
    monkeypatch.setattr(cli.Store, "counts", explode)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(["--vault", str(vault), "status"])
    assert code == 1 and "这是 kb 的缺陷" in err.getvalue() and "RuntimeError: Boom" in err.getvalue() and out.getvalue() == ""
