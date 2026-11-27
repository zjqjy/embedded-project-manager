"""git 提交。只做一件事：把指定的文件提交进 vault 的仓库。

- 只暂存本次动过的文件，不碰 vault 里其他未提交的改动。
- vault 不是 git 仓库（或 git 不可用）时不提交，返回 None，由调用方提示。
- Windows 上不弹控制台窗口（这个程序会被钩子和后台任务调用）。
"""
from __future__ import annotations

import subprocess
from pathlib import Path

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class GitError(Exception):
    pass


def _git(vault: Path, *args: str) -> subprocess.CompletedProcess:
    # stdin 接到 DEVNULL：作为 MCP server 运行时，标准输入是协议管道，
    # git（msys）会因为它挂住；git 的这些子命令都不读 stdin，接空是安全的。
    return subprocess.run(
        ["git", "-C", str(vault), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        creationflags=_NO_WINDOW, stdin=subprocess.DEVNULL,
    )


def repo_root(path: Path) -> Path | None:
    """path 所在仓库的根目录；不是仓库或没有 git 时返回 None。"""
    try:
        done = _git(path, "rev-parse", "--show-toplevel")
    except OSError:
        return None
    if done.returncode != 0:
        return None
    return Path(done.stdout.strip()).resolve()


def commit(vault: Path, paths: list[Path], message: str) -> str | None:
    """提交 paths（新增、修改、删除都算）。返回短哈希；没有可提交的内容或不是仓库时返回 None。"""
    root = repo_root(vault)
    if root is None or root != Path(vault).resolve():
        return None
    inside: list[str] = []
    for path in paths:
        try:
            inside.append(Path(path).resolve().relative_to(root).as_posix())
        except ValueError:
            continue  # 不在 vault 里：不提交，也不报错
    if not inside:
        return None
    staged = _git(vault, "add", "-A", "--", *inside)
    if staged.returncode != 0:
        raise GitError(f"git add 失败：{staged.stderr.strip()}")
    if _git(vault, "diff", "--cached", "--quiet").returncode == 0:
        return None
    done = _git(vault, "commit", "-q", "-m", message)
    if done.returncode != 0:
        raise GitError(f"git commit 失败：{done.stderr.strip()}")
    return _git(vault, "rev-parse", "--short", "HEAD").stdout.strip() or None
