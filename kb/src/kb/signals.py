"""使用信号：被返回过几次、哪些问题反复在问、哪些问题没找到答案。

这些都存在本地，不进 git：
- 它们是「读」的副作用。写进卡片的话，每次检索都会产生一次提交，把历史弄脏。
- 丢了也只是丢统计，不影响任何一张卡的内容。

「有效」不在这里：它决定一张卡能不能转正，是一个有分量的事实，所以写进卡片前言（见 store.mark_valid）。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import time
from pathlib import Path

from .config import Config

DOUBT_WINDOW_DAYS = 14     # 同一个问题在这个天数内反复出现，就记为可疑
DOUBT_AFTER = 2            # 反复出现的次数达到这个数


def _norm(query: str) -> str:
    """问题的指纹：小写、去掉空白和标点。"""
    return re.sub(r"[\s\W_]+", "", query.lower())


class Signals:
    def __init__(self, cfg: Config, root: Path | None = None, now: dt.datetime | None = None):
        self.cfg = cfg
        self.now = now or dt.datetime.now()
        # 按 vault 分开存：不同的库各自一套信号
        tag = re.sub(r"[^0-9A-Za-z]+", "-", str(cfg.vault.resolve())).strip("-")[-48:] or "default"
        base = root if root is not None else self._default_root()
        self.path = base / f"{tag}.json"
        self._data: dict | None = None

    @staticmethod
    def _default_root() -> Path:
        # 环境变量 KB_SIGNALS_DIR：测试和嵌入方用它把信号挪到别处，别和真实的 ~/.kb 混在一起
        override = os.environ.get("KB_SIGNALS_DIR", "").strip()
        return Path(override) if override else Path.home() / ".kb" / "signals"

    def _load(self) -> dict:
        if self._data is None:
            try:
                self._data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._data = {}
            if not isinstance(self._data, dict):
                self._data = {}
            self._data.setdefault("returned", {})   # 卡的路径 -> {"n": 次数, "last": 时间}
            self._data.setdefault("asked", {})      # 问题的指纹 -> {"q": 原文, "n": 次数, "last": 时间}
            self._data.setdefault("gaps", [])       # [{"q": 原文, "at": 时间}]
        return self._data

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")

    # ---------------------------------------------------------------- 读

    def calls(self) -> list[tuple[str, int]]:
        """每张卡被返回过几次。"""
        return [(rel, int(entry.get("n") or 0)) for rel, entry in self._load()["returned"].items()]

    def repeated(self) -> list[dict]:
        """短期内反复在问的问题：上一次给的结果大概没解决问题。"""
        cutoff = (self.now - dt.timedelta(days=DOUBT_WINDOW_DAYS)).isoformat(timespec="seconds")
        out = []
        for entry in self._load()["asked"].values():
            if int(entry.get("n") or 0) >= DOUBT_AFTER and str(entry.get("last", "")) >= cutoff:
                out.append({"query": entry.get("q", ""), "count": int(entry.get("n") or 0), "last": entry.get("last", "")})
        out.sort(key=lambda e: str(e["last"]), reverse=True)
        return out

    def asked_count(self, query: str) -> int:
        """这个问题在时间窗口内被问过几次（含这一次）。"""
        entry = self._load()["asked"].get(_norm(query))
        if not entry:
            return 0
        cutoff = (self.now - dt.timedelta(days=DOUBT_WINDOW_DAYS)).isoformat(timespec="seconds")
        return int(entry.get("n") or 0) if str(entry.get("last", "")) >= cutoff else 0

    def gaps(self, limit: int = 20) -> list[dict]:
        """没找到答案的问题，新的在前。

        先比序号：同一个问题一秒内问两次，时间字符串一模一样，分不出先后。
        没有序号的是旧版记下的数据，退回比时间。
        """
        out = list(self._load()["gaps"])
        out.sort(key=lambda e: (int(e.get("seq") or 0), str(e.get("at", ""))), reverse=True)
        return out[:limit]

    # ---------------------------------------------------------------- 写

    def record_returned(self, rel: str, query: str) -> None:
        data = self._load()
        entry = data["returned"].setdefault(rel, {})
        entry["n"] = int(entry.get("n") or 0) + 1
        entry["last"] = self.now.isoformat(timespec="seconds")
        self._save()

    def record_asked(self, query: str) -> int:
        """记一次提问，返回这是第几次搜索（全局递增，一定分得出先后）。"""
        data = self._load()
        key = _norm(query)
        if not key:
            return 0
        entry = data["asked"].setdefault(key, {"q": query, "n": 0})
        entry["n"] = int(entry.get("n") or 0) + 1
        entry["last"] = self.now.isoformat(timespec="seconds")
        seq = int(data.get("searches") or 0) + 1
        data["searches"] = seq
        entry["seq"] = seq
        self._save()
        return seq

    def record_gap(self, query: str, seq: int | None = None) -> None:
        data = self._load()
        key = _norm(query)
        if any(_norm(g.get("q", "")) == key for g in data["gaps"]):
            return  # 同一个问题只记一次
        gap = {"q": query, "at": self.now.isoformat(timespec="seconds")}
        if seq:
            gap["seq"] = seq
        data["gaps"].append(gap)
        self._save()

    def resolve_gap(self, query: str) -> bool:
        """这个问题后来有了答案，从缺口里划掉。"""
        data = self._load()
        key = _norm(query)
        before = len(data["gaps"])
        data["gaps"] = [g for g in data["gaps"] if _norm(g.get("q", "")) != key]
        changed = len(data["gaps"]) != before
        if changed:
            self._save()
        return changed
