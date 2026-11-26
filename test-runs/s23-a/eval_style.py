#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S23-A 实测 3：AI 味最小检测集（只读，不改 vault）。

  python eval_style.py

指标来源：lieflat-less-ai-tone 公开的结论（只借指标与思路，不调用其脚本），
按本库数据裁成能用程序算的最小集。每项给出「全库有多少卡触发」，用来定阈值。
"""
import json
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from eval_lexical import EV, EVAL_DIR, VAULT, SKIP  # noqa: E402

HERE = Path(__file__).parent
SEC_RE = re.compile(r"(?m)^#{2,3}\s+(.+)$")
BUT_RE = re.compile(r"不[是仅只]\s*.{1,30}?\s*[，,]?\s*(而)?是")
DASH = "——"


def body_of(text):
    return re.sub(r"^---\n.*?\n---\n", "", text, count=1, flags=re.S)


def sentences(body):
    parts = [s.strip() for s in re.split(r"[。！？；\n]+", re.sub(r"(?m)^\s*([-*#>|].*)$", "", body))]
    return [s for s in parts if len(re.findall(r"[\u4e00-\u9fff]", s)) >= 4]


def cv(xs):
    return statistics.pstdev(xs) / statistics.mean(xs) if len(xs) >= 3 and statistics.mean(xs) else None


def check(d):
    """返回这张卡触发的指标。d: {title, text, stem}"""
    body = body_of(d["text"])
    main = body.split("## 相关")[0]
    sents = sentences(main)
    cjk = lambda s: len(re.findall(r"[\u4e00-\u9fff]", s))
    title = d["title"]
    secs = [m.group(1).strip() for m in SEC_RE.finditer(main) if m.group(1).strip() != "相关"]
    hits = {}
    if cjk(title) > 25:
        hits["标题过长(>25汉字)"] = cjk(title)
    if re.search(r"[：:，,；;].{6,}", title):
        hits["标题含多个分句"] = 1
    if DASH in main:
        hits["破折号"] = main.count(DASH)
    if BUT_RE.search(main):
        hits["不是A而是B"] = len(BUT_RE.findall(main))
    # 同义换词：同段里 4 字短语高频交替（用互信息近似太重，这里用「一句里 3 个及以上顿号并列」代替）
    dense = [s for s in sents if s.count("、") >= 3]
    if dense:
        hits["密集并列"] = len(dense)
    if len(secs) >= 4:
        hits["小节过多(>=4)"] = len(secs)
    templated = {"现象", "根因", "解法", "注意", "决定", "为什么", "影响范围", "被否掉的备选", "目标", "当前进展", "待办", "已踩的坑"}
    if sum(1 for s in secs if re.sub(r"^[：:，,].*$", "", s) in templated) >= 3:
        hits["模板骨架"] = 1
    lens = [cjk(s) for s in sents]
    c = cv(lens)
    if c is not None and c < 0.35 and len(lens) >= 5:
        hits["句长过匀"] = round(c, 2)
    if re.search(r"(标志着|至关重要|不可或缺|里程碑|彰显|凸显|奠定)", main):
        hits["空泛拔高"] = 1
    if re.search(r"(首先|其次|最后)[，,]", main):
        hits["首先其次最后"] = 1
    return hits


def main():
    rows = []
    for d in EV["dirs"]:
        base = VAULT / d
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*.md")):
            if SKIP & set(p.parts):
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            m = re.search(r"^#\s+(.+)$", text, re.M)
            rows.append({"rel": str(p.relative_to(VAULT)), "title": (m.group(1).strip() if m else p.stem), "text": text})

    only_cards = [r for r in rows if r["rel"].startswith("08_快捕")]
    for label, group in (("全部笔记", rows), ("仅快捕卡", only_cards)):
        tally, n = {}, len(group)
        for r in group:
            for k in check(r):
                tally[k] = tally.get(k, 0) + 1
        print(f"== {label}（{n} 篇）触发率")
        for k, v in sorted(tally.items(), key=lambda x: -x[1]):
            print(f"  {k:<16} {v:>3}  {v / n:5.0%}")
        clean = sum(1 for r in group if not check(r))
        print(f"  {'（一项都不触发）':<14} {clean:>3}  {clean / n:5.0%}\n")

    titles = sorted((len(re.findall(r"[\u4e00-\u9fff]", r["title"])) for r in only_cards))
    q = statistics.quantiles(titles, n=10)
    print(f"快捕卡标题汉字数: 中位 {statistics.median(titles):.0f}, p75 {q[6]:.0f}, p90 {q[8]:.0f}, 最大 {max(titles)}")
    print("建议阈值: 25 字 → 触发 {:.0%}；30 字 → 触发 {:.0%}".format(
        sum(1 for t in titles if t > 25) / len(titles), sum(1 for t in titles if t > 30) / len(titles)))
    (EVAL_DIR / "result-style.json").write_text(
        json.dumps([{"rel": r["rel"], "hits": check(r)} for r in rows], ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
