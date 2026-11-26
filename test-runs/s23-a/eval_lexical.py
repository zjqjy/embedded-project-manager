#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S23-A 实测 1：中文检索三方案对比（只读，不改 vault）。

  python eval_lexical.py            跑 24 题，输出每题名次和汇总

评测集与结果不放版本库（含个人笔记的标题），放在仓库外：
  目录由环境变量 EM_EVAL_DIR 指定；未设置时用 ~/.em/eval/<本目录名>（即 ~/.em/eval/s23-a/）。
  评测集文件 eval-questions.json 里登记了 vault 路径和每题应命中的卡。

方案：
  A 现有做法 —— 中文切二元组，标题×3 / tags×2 / 正文计数封顶 3 / 整串命中 +5（复刻 tools/vault/search.py，单查询）
  B 分词+FTS5 —— jieba 分词后写入 SQLite FTS5，bm25() 排序
  C 分词+FTS5+查询扩展 —— 同 B，查询再并上原文里的英文/数字 token
  D 二元组+FTS5 —— 沿用 A 的二元组切法，但交给 FTS5 用 bm25() 排序（不依赖分词库）

更正（2026-11-26）：首版 a_tokens 把「非中文替换成空格」写反成「中文替换成空格」，
A 组实际只有英文词和整串匹配，低估了现有做法。已按 search.py 原逻辑修正，并补 D 组对照。
"""
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

import jieba

HERE = Path(__file__).parent
import os  # noqa: E402

EVAL_DIR = Path(os.environ.get("EM_EVAL_DIR") or (Path.home() / ".em" / "eval" / HERE.name)).expanduser()
EV = json.loads((EVAL_DIR / "eval-questions.json").read_text(encoding="utf-8-sig"))
if not EV or not EV.get("questions"):
    raise SystemExit(f"评测集缺失或为空：{EVAL_DIR / 'eval-questions.json'}（可用环境变量 EM_EVAL_DIR 指定目录）")
VAULT = Path(EV["vault"])
SKIP = {".git", ".obsidian", ".em", ".scripts", ".prompts", ".logs", "06_归档", "assets", "node_modules"}
ASCII_RE = re.compile(r"[A-Za-z][A-Za-z0-9_+.-]{1,}|0x[0-9a-fA-F]+|\d{2,}")
CJK_RE = re.compile(r"[\u4e00-\u9fff]+")
NUM_RE = re.compile(r"\d{1,3}(?:\.\d{1,3}){3}|\d{4,}")
YEAR_RE = re.compile(r"^(19|20)\d{2}$")
TOP = 5


def load_docs():
    docs = []
    for d in EV["dirs"]:
        base = VAULT / d
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*.md")):
            if SKIP & set(p.parts):
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            m = re.search(r"^#\s+(.+)$", text, re.M)
            title = m.group(1).strip() if m else p.stem
            docs.append({"rel": str(p.relative_to(VAULT)), "title": title, "text": text, "stem": p.stem})
    return docs


# ---------- A：现有做法（复刻 tools/vault/search.py 的计分） ----------
def a_tokens(text):
    """与 tools/vault/search.py 的 tokenize 一致：英文词 + IP/长数字 + 中文二元组。"""
    words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9_+-]{1,}", text)]
    nums = [n for n in NUM_RE.findall(text) if not YEAR_RE.match(n)]
    cjk_only = re.sub(r"[^\u4e00-\u9fff]", " ", text)  # 非中文替换成空格（search.py 原逻辑）
    grams = []
    for chunk in cjk_only.split():
        grams += [chunk[i:i + 2] for i in range(len(chunk) - 1)]
    return words + nums + grams


def score_a(docs, q):
    """复刻 search.py 的 score_one（单查询、不带 expand）：标题×3、tags×2、正文计数封顶 3、整串命中 +5。"""
    toks = [t for t in a_tokens(q) if t]
    out = []
    qn = " ".join(q.split()).lower()
    for d in docs:
        text = d["text"]
        body, title_l = text.lower(), d["title"].lower()
        fm = re.match(r"^---\n(.*?)\n---\n", text, re.S)
        tm = re.search(r"^tags:.*$", fm.group(1), re.M) if fm else None
        tags_l = tm.group(0).lower() if tm else ""
        s = 0
        for t in set(toks):
            if t in title_l:
                s += 3
            if t in tags_l:
                s += 2
            n = body.count(t)
            if n:
                s += min(n, 3)
        for qq in {qn, qn.replace(" ", "")}:
            if len(qq) >= 4 and qq in body:
                s += 5
                break
        if s > 0:
            out.append((s, d["rel"]))
    out.sort(key=lambda x: -x[0])
    return [r for _, r in out][:TOP]


# ---------- B / C：jieba + FTS5 ----------
def seg(text):
    """jieba 分词；英文/数字串保留原样，单字丢弃（单字噪声大）。"""
    toks = []
    buf = []
    for piece in re.split(r"(" + ASCII_RE.pattern + r")", text):
        if not piece:
            continue
        if ASCII_RE.fullmatch(piece):
            toks.append(piece.lower())
        else:
            for w in jieba.cut(piece):
                w = w.strip()
                if len(w) >= 2:
                    toks.append(w.lower())
                elif CJK_RE.fullmatch(w):
                    buf.append(w)  # 单字暂存，不索引
    return toks


def build_fts(docs, tokenizer=seg):
    con = sqlite3.connect(":memory:")
    con.execute("create virtual table t using fts5(rel, title, body, tokenize='unicode61')")
    con.executemany(
        "insert into t(rel, title, body) values (?,?,?)",
        [(d["rel"], " ".join(tokenizer(d["title"])), " ".join(tokenizer(d["text"]))) for d in docs],
    )
    return con


def qexpr_b(q, tokenizer=seg):
    toks = tokenizer(q)
    return " OR ".join('"%s"' % t.replace('"', "") for t in toks)


def qexpr_c(q):
    """B 的基础上，把查询里的英文/数字原样并进来，并对每个词加前缀匹配。"""
    parts = []
    for t in seg(q):
        t = t.replace('"', "")
        parts.append('"%s"' % t)
        if ASCII_RE.fullmatch(t):
            parts.append('"%s"*' % t)
    return " OR ".join(parts)


def rank_fts(con, qexpr):
    rows = con.execute("select rel, bm25(t) from t where t match ? order by bm25(t) limit ?", (qexpr, TOP)).fetchall()
    return [r[0] for r in rows]


def main():
    docs = load_docs()
    print(f"docs indexed: {len(docs)}")
    con = build_fts(docs)
    con_d = build_fts(docs, tokenizer=a_tokens)
    t0 = time.time()
    for q in EV["questions"]:
        score_a(docs, q["q"])
    ta = (time.time() - t0) / len(EV["questions"]) * 1000
    t0 = time.time()
    for q in EV["questions"]:
        con.execute("select rel from t where t match ? limit 5", (qexpr_b(q["q"]),)).fetchall()
    tb = (time.time() - t0) / len(EV["questions"]) * 1000

    methods = (
        ("A 现有二元组", lambda q: score_a(docs, q)),
        ("B 分词+FTS5", lambda q: rank_fts(con, qexpr_b(q))),
        ("C 分词+FTS5+扩展", lambda q: rank_fts(con, qexpr_c(q))),
        ("D 二元组+FTS5", lambda q: rank_fts(con_d, qexpr_b(q, tokenizer=a_tokens))),
    )
    names = [n for n, _ in methods]
    res = {n: {} for n in names}
    detail = []
    for q in EV["questions"]:
        want = q["expect"]
        row = {"id": q["id"], "kind": q["kind"], "q": q["q"]}
        for name, fn in methods:
            ranked = fn(q["q"])[:TOP]
            rank = ranked.index(want) + 1 if want in ranked else None
            row[name] = rank
            res[name][q["kind"]] = res[name].get(q["kind"], []) + [rank]
        detail.append(row)

    print(f"avg latency per query: A {ta:.1f} ms | B {tb:.1f} ms")
    print()
    print(f"{'题':<8}{'类型':<8}" + "".join(f"{n:>18}" for n in names) + "  问题")
    for r in detail:
        f = lambda x: "-" if x is None else str(x)
        print(f"{r['id']:<8}{r['kind']:<8}" + "".join(f"{f(r[n]):>18}" for n in names) + f"  {r['q']}")
    print()
    print(f"{'类型':<10}" + "".join(f"{n:>18}" for n in names))
    for kind in ["两字词", "同义改写", "英文术语", "直接提问", "全部"]:
        line = f"{kind:<10}"
        for n in names:
            ranks = [x for k, v in res[n].items() if kind == "全部" or k == kind for x in v]
            t1 = sum(1 for x in ranks if x == 1)
            t5 = sum(1 for x in ranks if x)
            line += f"{t1:>9}/{t5:<8}"
        print(line)
    (EVAL_DIR / "result-lexical.json").write_text(json.dumps(detail, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
