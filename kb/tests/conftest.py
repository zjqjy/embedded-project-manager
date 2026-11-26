"""测试公用：把源码目录加进导入路径；提供一个带 git 和最小配置的临时 vault。"""
from __future__ import annotations

import contextlib
import io
import subprocess
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from kb import cli, config  # noqa: E402
from kb.signals import Signals  # noqa: E402


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} 失败: {done.stderr}")
    return done.stdout.strip()


def run(vault: Path | None, *args: str) -> tuple[int, str, str]:
    """从命令行入口走一遍，返回（退出码，标准输出，标准错误）。"""
    out, err = io.StringIO(), io.StringIO()
    argv = ["--vault", str(vault), *args] if vault is not None else list(args)
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


@pytest.fixture
def vault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """带 git 的临时 vault：卡片目录、旧卡目录、配置文件都已就位，并有一次种子提交。"""
    monkeypatch.setenv(config.USER_CONFIG_ENV, str(tmp_path / "no-user-config.toml"))
    monkeypatch.delenv(config.VAULT_ENV, raising=False)
    # 把「今天」固定下来：卡片的文件名带日期，不固定的话测试过了午夜就会坏。
    monkeypatch.setenv("KB_TODAY", "2026-11-26")
    # 使用信号默认写到 ~/.kb/，测试里改到临时目录，别把测试数据和真实的混在一起
    monkeypatch.setattr(Signals, "_default_root", staticmethod(lambda: tmp_path / "signals"))
    root = tmp_path / "vault"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "config", "user.name", "kb-test")
    git(root, "config", "user.email", "kb@test.invalid")
    git(root, "config", "commit.gpgsign", "false")
    git(root, "config", "core.autocrlf", "false")
    (root / "08_快捕").mkdir()
    (root / "30_方法论").mkdir()
    config.init(root, index_dirs=["09_知识卡", "08_快捕", "30_方法论"])
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "seed")
    return root


def commit_count(root: Path) -> int:
    return int(git(root, "rev-list", "--count", "HEAD"))


def make_pdf(path: Path, text: str = "") -> None:
    """手工拼一个最小的单页 PDF。text 为空时没有任何文字。"""
    def esc(s: str) -> str:
        return s.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        None,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    stream = f"BT /F1 18 Tf 72 720 Td ({esc(text)}) Tj ET".encode("latin-1", "replace")
    objects[3] = b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(out))
