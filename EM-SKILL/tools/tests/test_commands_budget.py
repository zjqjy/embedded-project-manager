"""S23-E 验收：commands/ 文档精简的硬约束测试。

- commands/*.md 总行数 ≤ 900
- 每个文件 ≤ 60 行（一页）
- 24 个命令文档一个不少
- new.md 仍保留用户明确的澄清规则：确认后才继续、一次一问
"""

from __future__ import annotations

from pathlib import Path

COMMANDS_DIR = Path(__file__).resolve().parents[2] / "commands"

EXPECTED_COMMANDS = [
    "arch.md", "ask.md", "digest.md", "disc.md", "gi.md", "help.md",
    "init.md", "logs-clean.md", "migrate-state.md", "migrate.md", "new.md",
    "note.md", "pi.md", "pro.md", "rec.md", "result.md", "sessions.md",
    "setup.md", "si.md", "stat.md", "sum.md", "sw.md", "vault.md", "verify.md",
]

TOTAL_LINE_BUDGET = 900
PER_FILE_LINE_BUDGET = 60


def _lines(name: str) -> list[str]:
    return (COMMANDS_DIR / name).read_text(encoding="utf-8").splitlines()


def test_all_command_files_present() -> None:
    actual = sorted(p.name for p in COMMANDS_DIR.glob("*.md"))
    assert actual == sorted(EXPECTED_COMMANDS), (
        f"命令文档必须 24 个一个不少；实际: {actual}"
    )


def test_total_lines_within_budget() -> None:
    total = sum(len(_lines(name)) for name in EXPECTED_COMMANDS)
    assert total <= TOTAL_LINE_BUDGET, (
        f"commands/ 总行数 {total} 超出预算 {TOTAL_LINE_BUDGET}"
    )


def test_each_file_within_one_page() -> None:
    for name in EXPECTED_COMMANDS:
        n = len(_lines(name))
        assert n <= PER_FILE_LINE_BUDGET, (
            f"{name} 共 {n} 行，超出单页预算 {PER_FILE_LINE_BUDGET}"
        )


def test_new_md_keeps_clarify_rules() -> None:
    text = "\n".join(_lines("new.md"))
    # 一次一问
    assert "一次一问" in text, "new.md 必须保留「一次一问」澄清规则"
    # 理解摘要经用户确认才继续
    assert "确认" in text and "摘要" in text, (
        "new.md 必须保留「理解摘要经用户确认才继续」的硬闸门"
    )
