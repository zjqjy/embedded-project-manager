"""S23-G 存量迁移与清理：全部用临时目录里的假 vault 和假项目，不碰真实环境。"""
from __future__ import annotations

import os
import shutil
from pathlib import Path, PurePosixPath

import pytest

from kb import config

from conftest import run

TODAY = "2026-11-27"
EMSTATE = Path(__file__).resolve().parents[2] / "EM-SKILL" / "tools" / "emstate.py"


@pytest.fixture
def plain_vault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """不带 git 的最小 vault：迁移不提交，测试只需要文件。"""
    monkeypatch.setenv(config.USER_CONFIG_ENV, str(tmp_path / "no-user-config.toml"))
    monkeypatch.delenv(config.VAULT_ENV, raising=False)
    monkeypatch.setenv("KB_TODAY", TODAY)
    monkeypatch.setattr("kb.signals.Signals._default_root", staticmethod(lambda: tmp_path / "signals"))
    root = tmp_path / "vault"
    root.mkdir()
    return root


def snapshot(root: Path) -> dict[str, str]:
    import hashlib

    out = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            out[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def make_card(path: Path, meta: str, body: str) -> str:
    text = f"---\n{meta}\n---\n# 标题\n\n{body}\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return text


def fake_project(tmp_path: Path, *, emv2: bool = True, em: bool = True) -> Path:
    project = tmp_path / "project"
    project.mkdir()
    if em:
        feature = project / ".em" / "features" / "S99-demo"
        feature.mkdir(parents=True)
        (feature / "plan.md").write_text("# 计划\n\n人工写的决策正文，一个字不能动。\n", encoding="utf-8", newline="\n")
        readme = project / ".em" / "features" / "README.md"
        readme.write_text("# 步骤索引\n\n| 步骤 | 名称 | 状态 | 目录 |\n|---|---|---|---|\n", encoding="utf-8", newline="\n")
    if emv2:
        old = project / ".emv2" / "discussion"
        old.mkdir(parents=True)
        (old / "note.md").write_text("旧版内容\n", encoding="utf-8", newline="\n")
        (project / ".emv2" / "state.md").write_text("sess-old\n", encoding="utf-8", newline="\n")
    return project


# ---------------------------------------------------------------- 补 domain

def test_domains_filled_and_body_untouched(plain_vault: Path, monkeypatch):
    monkeypatch.setenv("KB_EMSTATE", "nowhere/emstate.py")
    v = plain_vault
    old = make_card(v / "10_嵌入式" / "a.md", "status: 快捕\ncreated: 2025-01-01", "正文第一段。")
    make_card(v / "20_自媒体" / "b.md", "status: 待确认", "正文第二段。")
    make_card(v / "笔记" / "c.md", "status: 快捕", "推不出来的那篇。")
    make_card(v / "10_嵌入式" / "esp32" / "d.md", "status: 快捕", "子目录里那张。")
    config.init(v, index_dirs=["10_嵌入式", "20_自媒体", "笔记", "08_快捕"])

    code, out, _ = run(v, "migrate", "--domains", "--apply")
    assert code == 0, out
    text_a = (v / "10_嵌入式" / "a.md").read_text(encoding="utf-8")
    assert "domain: 嵌入式" in text_a
    assert "domain: 自媒体" in (v / "20_自媒体" / "b.md").read_text(encoding="utf-8")
    # 正文逐字未变
    assert text_a.endswith(old[old.index("---\n# 标题"):])
    assert "正文第一段。" in text_a and "正文第二段。" in (v / "20_自媒体" / "b.md").read_text(encoding="utf-8")
    # 子目录里的卡和一级目录下的推出来的一样
    assert "domain: 嵌入式" in (v / "10_嵌入式" / "esp32" / "d.md").read_text(encoding="utf-8")
    # 白名单外的留空并被报告
    text_c = (v / "笔记" / "c.md").read_text(encoding="utf-8")
    assert "domain" not in text_c
    assert "笔记/c.md" in out and "目录名不是知识领域" in out


def test_domains_whitelist_real_layout(plain_vault: Path):
    """按真实 vault 的目录名建卡：只有白名单目录下的被填，其余留空报告，正文一个字不动。"""
    v = plain_vault
    cases = {
        "08_快捕/a.md": None,
        "30_方法论/b.md": None,  # 方法论是体裁不是领域，留空
        "10_嵌入式/c.md": "嵌入式",
        "10_嵌入式/esp32/d.md": "嵌入式",
        "01_日记/e.md": None,
        "公司知识库/f.md": None,
    }
    originals = {}
    for rel, _ in cases.items():
        originals[rel] = make_card(v / rel, "status: 快捕", f"{rel} 的正文。")
    config.init(v, index_dirs=[PurePosixPath(rel).parts[0] for rel in cases])

    code, out, _ = run(v, "migrate", "--domains", "--apply")
    assert code == 0, out

    for rel, expect in cases.items():
        path = v / rel
        text = path.read_text(encoding="utf-8")
        # 正文逐字未变（去掉可能新塞进前言的 domain 行之后，其余与原文一致）
        body = text[text.index("---\n# 标题"):]
        assert body == originals[rel][originals[rel].index("---\n# 标题"):], rel
        if expect is None:
            assert "domain:" not in text, rel
            assert rel in out and "目录名不是知识领域" in out
        else:
            assert f"domain: {expect}" in text, rel
            assert f"补：{rel}" in out
    # 08_快捕 等绝不误填
    filled_names = [line for line in out.splitlines() if "补：" in line]
    assert all("08_快捕" not in ln and "01_日记" not in ln and "公司知识库" not in ln for ln in filled_names)


def test_domains_dry_run_writes_nothing(plain_vault: Path, monkeypatch):
    monkeypatch.setenv("KB_EMSTATE", "nowhere/emstate.py")
    v = plain_vault
    make_card(v / "10_嵌入式" / "a.md", "status: 快捕", "正文。")
    config.init(v, index_dirs=["10_嵌入式"])
    before = snapshot(v)
    code, out, _ = run(v, "migrate")
    assert code == 0, out
    assert snapshot(v) == before
    assert "补：10_嵌入式/a.md" in out


# ---------------------------------------------------------------- 升级 .em/

def test_upgrade_em_restores_status_json(plain_vault: Path, monkeypatch):
    v = plain_vault
    project = fake_project(v.parent)
    monkeypatch.setenv("KB_EMSTATE", str(EMSTATE))
    code, out, _ = run(v, "migrate", "--upgrade-em", "--project", str(project), "--apply")
    assert code == 0, out
    status = project / ".em" / "features" / "S99-demo" / "status.json"
    assert status.is_file()
    plan = (project / ".em" / "features" / "S99-demo" / "plan.md").read_text(encoding="utf-8")
    assert "人工写的决策正文，一个字不能动。" in plan


def test_upgrade_em_dry_run_reports_not_fixes(plain_vault: Path, monkeypatch):
    v = plain_vault
    project = fake_project(v.parent)
    monkeypatch.setenv("KB_EMSTATE", str(EMSTATE))
    before = snapshot(project)
    code, out, _ = run(v, "migrate", "--upgrade-em", "--project", str(project))
    assert code == 0, out
    assert "将修" in out
    assert not (project / ".em" / "features" / "S99-demo" / "status.json").exists()
    assert snapshot(project) == before


# ---------------------------------------------------------------- 归档 .emv2/

def test_archive_emv2_moves_and_deletes(plain_vault: Path, monkeypatch):
    v = plain_vault
    project = fake_project(v.parent)
    monkeypatch.setenv("KB_EMSTATE", "nowhere/emstate.py")
    code, out, _ = run(v, "migrate", "--archive-emv2", "--project", str(project), "--apply")
    assert code == 0, out
    dest = project / ".em" / "history" / f"emv2-{TODAY}"
    assert (dest / "discussion" / "note.md").read_text(encoding="utf-8") == "旧版内容\n"
    assert (dest / "state.md").read_text(encoding="utf-8") == "sess-old\n"
    assert not (project / ".emv2").exists()


def test_archive_emv2_aborts_when_backup_fails(plain_vault: Path, monkeypatch):
    """备份写不进去时：程序报错退出，原 .emv2/ 必须还在，也不能出现半成品归档。"""
    v = plain_vault
    project = fake_project(v.parent)
    monkeypatch.setenv("KB_EMSTATE", "nowhere/emstate.py")
    # 让备份区没法创建：在 .kb/migrate-backup 的位置放一个同名文件
    blocker = v / ".kb" / "migrate-backup"
    blocker.parent.mkdir(parents=True)
    blocker.write_text("占用", encoding="utf-8")
    before = snapshot(project)
    code, out, err = run(v, "migrate", "--archive-emv2", "--project", str(project), "--apply")
    assert code != 0
    assert (project / ".emv2" / "state.md").read_text(encoding="utf-8") == "sess-old\n"
    assert snapshot(project) == before
    assert not list((project / ".em" / "history").glob("emv2-*")) if (project / ".em" / "history").is_dir() else True


# ---------------------------------------------------------------- 退位旧脚本

def test_retire_scripts_moves_and_manifest(plain_vault: Path, monkeypatch):
    v = plain_vault
    scripts = v / "scripts"
    scripts.mkdir()
    (scripts / "lifecycle_scan.py").write_text("# old\n", encoding="utf-8")
    (scripts / "audit_vault.py").write_text("# old\n", encoding="utf-8")
    (v / "宪法.md").write_text("# 宪法\n\n提交信息要带 AI 前缀。\n", encoding="utf-8")
    config.init(v, index_dirs=["08_快捕"])

    code, out, _ = run(v, "migrate", "--retire-scripts", "--apply")
    assert code == 0, out
    retired = v / "_retired" / TODAY
    assert (retired / "lifecycle_scan.py").read_text(encoding="utf-8") == "# old\n"
    assert (retired / "宪法.md").is_file()
    assert not (scripts / "lifecycle_scan.py").exists()
    manifest = (retired / "清单.md").read_text(encoding="utf-8")
    assert "lifecycle_scan.py" in manifest and "三道门" in manifest
    assert "audit_vault.py" in manifest and "kb check" in manifest
    assert "提交信息用平常的话写" in manifest
    assert "宪法.md" in manifest


def test_retire_scripts_finds_hidden_scripts_dir(plain_vault: Path):
    """真实 vault 里旧脚本在隐藏目录 .scripts/ 下：已列名的被移走，.obsidian/ 一个字不动。"""
    v = plain_vault
    scripts = v / ".scripts"
    scripts.mkdir()
    (scripts / "audit_vault.py").write_text("# old\n", encoding="utf-8")
    (scripts / "daily_archive.ps1").write_text("# old\n", encoding="utf-8")
    (scripts / "not_listed.py").write_text("# keep\n", encoding="utf-8")  # 未列名的不动
    obsidian = v / ".obsidian"
    obsidian.mkdir()
    (obsidian / "app.json").write_text("{}", encoding="utf-8")
    config.init(v, index_dirs=["08_快捕"])

    code, out, _ = run(v, "migrate", "--retire-scripts", "--apply")
    assert code == 0, out
    retired = v / "_retired" / TODAY
    assert (retired / "audit_vault.py").read_text(encoding="utf-8") == "# old\n"
    assert (retired / "daily_archive.ps1").read_text(encoding="utf-8") == "# old\n"
    assert not (scripts / "audit_vault.py").exists()
    # 未列名的脚本和 .obsidian/ 里的文件一个都没动
    assert (scripts / "not_listed.py").read_text(encoding="utf-8") == "# keep\n"
    assert (obsidian / "app.json").read_text(encoding="utf-8") == "{}"
    manifest = (retired / "清单.md").read_text(encoding="utf-8")
    assert ".scripts/audit_vault.py" in manifest


def test_retire_scripts_reports_empty_hidden_scripts_dir(plain_vault: Path):
    """「.scripts/ 下没有」要如实报告，不能静默。"""
    v = plain_vault
    (v / ".scripts").mkdir()
    config.init(v, index_dirs=["08_快捕"])
    code, out, _ = run(v, "migrate", "--retire-scripts", "--apply")
    assert code == 0, out
    assert ".scripts" in out and "没有要退位的旧脚本" in out
    assert not (v / "_retired" / TODAY / "清单.md").exists()


def test_retire_dry_run_writes_nothing(plain_vault: Path):
    v = plain_vault
    (v / "scripts").mkdir()
    (v / "scripts" / "codex_daemon.py").write_text("# old\n", encoding="utf-8")
    before = snapshot(v)
    code, out, _ = run(v, "migrate", "--retire-scripts")
    assert code == 0, out
    assert snapshot(v) == before
    assert not (v / "_retired").exists()


def test_retire_reports_ai_prefix_leftovers(plain_vault: Path):
    v = plain_vault
    (v / "30_其他").mkdir(parents=True)
    (v / "30_其他" / "tpl.md").write_text("---\n---\n提交信息须带 AI 前缀标注。\n", encoding="utf-8")
    code, out, _ = run(v, "migrate", "--retire-scripts", "--apply")
    assert code == 0, out
    assert "30_其他/tpl.md" in out
    assert (v / "30_其他" / "tpl.md").read_text(encoding="utf-8").endswith("提交信息须带 AI 前缀标注。\n")


# ---------------------------------------------------------------- 全流程与检索

def test_dry_run_full_changes_nothing(plain_vault: Path, monkeypatch):
    v = plain_vault
    project = fake_project(v.parent)
    make_card(v / "08_快捕" / "old.md", "status: 快捕", "老卡。")
    config.init(v, index_dirs=["08_快捕"])
    (v / "scripts").mkdir()
    (v / "scripts" / "fix_links_s1b.py").write_text("x = 1\n", encoding="utf-8")
    before_vault, before_project = snapshot(v), snapshot(project)
    code, out, _ = run(v, "migrate", "--project", str(project))
    assert code == 0, out
    assert snapshot(v) == before_vault
    assert snapshot(project) == before_project
    assert "dry-run" in out


def test_migrated_old_card_still_searchable_as_candidate(plain_vault: Path):
    v = plain_vault
    make_card(v / "08_快捕" / "old.md", "status: 快捕", "STM32 串口波特率要用 115200 才对。")
    config.init(v, index_dirs=["08_快捕"])
    code, out, _ = run(v, "migrate", "--domains", "--retire-scripts", "--apply")
    assert code == 0, out
    code, out, err = run(v, "search", "串口 波特率")
    assert code == 0, (out, err)
    assert "STM32 串口波特率" in out
    assert "候选" in out and "尚未转正" in out


def test_apply_backs_up_touched_files(plain_vault: Path):
    v = plain_vault
    make_card(v / "10_嵌入式" / "a.md", "status: 快捕", "内容。")
    config.init(v, index_dirs=["10_嵌入式"])
    (v / "scripts").mkdir()
    (v / "scripts" / "migrate_s1b.py").write_text("x = 1\n", encoding="utf-8")
    code, out, _ = run(v, "migrate", "--domains", "--retire-scripts", "--apply")
    assert code == 0, out
    backups = list((v / ".kb" / "migrate-backup").iterdir())
    assert len(backups) == 1
    ts = backups[0]
    assert (ts / "10_嵌入式" / "a.md").is_file()
    assert (ts / "scripts" / "migrate_s1b.py").is_file()
