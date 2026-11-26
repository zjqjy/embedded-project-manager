#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S23-A 实测 2：语义检索对比（只读，不改 vault）。需在隔离环境 .venv-sem 里跑。

  .venv-sem\Scripts\python.exe eval_semantic.py

方案：
  B            jieba + FTS5 bm25（eval_lexical.py 里最好的关键词方案）
  V            仅中文语义向量（BAAI/bge-small-zh-v1.5，余弦相似，暴力检索）
  B+V          B 与 V 各取前 20，按名次融合（RRF）
  B+V(去文件名) 同 B+V，但文档向量不拼文件名，避免长文件名重复标题
"""
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

sys.path.insert(0, str(Path(__file__).parent))
from eval_lexical import EV, EVAL_DIR, VAULT, SKIP, build_fts, load_docs, qexpr_b  # noqa: E402

HERE = Path(__file__).parent
TOP, CAND, K_RRF = 5, 20, 60
MODEL = "BAAI/bge-small-zh-v1.5"


def main():
    docs = load_docs()
    con = build_fts(docs)
    model = TextEmbedding(model_name=MODEL, cache_dir=str(HERE / ".model-cache"))

    def embed(texts):
        return np.stack([np.asarray(v, dtype=np.float32) for v in model.embed(texts, batch_size=16)])

    bodies = [re.sub(r"^---\n.*?\n---\n", "", d["text"], count=1, flags=re.S) for d in docs]
    t0 = time.time()
    emb_full = embed([d["stem"][:60] + "\n" + b for d, b in zip(docs, bodies)])
    emb_body = embed(bodies)
    t_index = time.time() - t0
    for e in (emb_full, emb_body):
        e /= np.linalg.norm(e, axis=1, keepdims=True) + 1e-9

    qs = [q["q"] for q in EV["questions"]]
    t0 = time.time()
    qe = embed(qs)
    t_q = (time.time() - t0) / len(qs) * 1000
    qe /= np.linalg.norm(qe, axis=1, keepdims=True) + 1e-9

    def top_lex(q, n):
        return [r[0] for r in con.execute("select rel from t where t match ? order by bm25(t) limit ?", (qexpr_b(q), n))]

    def top_vec(qv, em, n):
        sims = em @ qv
        idx = np.argpartition(-sims, n)[:n]
        return [docs[i]["rel"] for i in idx[np.argsort(-sims[idx])]]

    def rrf(*lists):
        s = {}
        for lst in lists:
            for r, rel in enumerate(lst):
                s[rel] = s.get(rel, 0.0) + 1.0 / (K_RRF + r + 1)
        return [k for k, _ in sorted(s.items(), key=lambda x: -x[1])][:TOP]

    names = ["B 关键词", "V 仅语义", "B+V 融合", "B+V 去文件名"]
    detail, agg = [], {n: {} for n in names}
    for q, qv in zip(EV["questions"], qe):
        lx, vc = top_lex(q["q"], CAND), top_vec(qv, emb_full, CAND)
        ranked = [lx[:TOP], vc[:TOP], rrf(lx, vc), rrf(lx, top_vec(qv, emb_body, CAND))]
        row = {"id": q["id"], "kind": q["kind"]}
        for n, rk in zip(names, ranked):
            rank = rk.index(q["expect"]) + 1 if q["expect"] in rk else None
            row[n] = rank
            agg[n][q["kind"]] = agg[n].get(q["kind"], []) + [rank]
        detail.append(row)

    n_tok = sum(len(b) for b in bodies)
    print(f"docs {len(docs)}; index {n_tok} chars → {t_index:.1f}s ({t_index / len(docs) * 1000:.0f} ms/doc)")
    print(f"query embed latency: {t_q:.0f} ms/query; dim={qe.shape[1]}")
    print()
    print(f"{'题':<8}{'类型':<8}" + "".join(f"{n:>12}" for n in names) + "  问题")
    for r in detail:
        f = lambda x: "-" if x is None else str(x)
        print(f"{r['id']:<8}{r['kind']:<8}" + "".join(f"{f(r[n]):>12}" for n in names) + f"  {dict((x['id'], x['q']) for x in EV['questions'])[r['id']]}")
    print()
    print(f"{'类型':<10}" + "".join(f"{n:>16}" for n in names))
    for kind in ["两字词", "同义改写", "英文术语", "直接提问", "全部"]:
        line = f"{kind:<10}"
        for n in names:
            rs = [x for k, v in agg[n].items() if kind == "全部" or k == kind for x in v]
            line += f"{sum(1 for x in rs if x == 1):>8}/{sum(1 for x in rs if x):<7}"
        print(line)
    (EVAL_DIR / "result-semantic.json").write_text(json.dumps(detail, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
