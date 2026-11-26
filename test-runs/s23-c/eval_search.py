# S23-C 评测：用 S23-A 的 24 题，量新检索模块（在临时 vault 里，不碰真实库，只输出数字）
#
#   python test-runs/s23-c/eval_search.py
#
# 评测集在仓库外（~/.em/eval/s23-a/eval-questions.json），因为里面有真实卡片的标题。
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "kb" / "src"))
sys.path.insert(0, str(REPO / "kb" / "tests"))

from kb import config  # noqa: E402
from kb.search import Search, chunks_of  # noqa: E402
from kb.store import Store  # noqa: E402

EVAL_DIR = Path(os.environ.get("EM_EVAL_DIR") or (Path.home() / ".em" / "eval" / "s23-a"))


def main() -> int:
    ev = json.loads((EVAL_DIR / "eval-questions.json").read_text(encoding="utf-8-sig"))
    source = Path(ev["vault"])
    sandbox = Path(tempfile.mkdtemp(prefix="kb-eval-"))
    vault = sandbox / "vault"
    vault.mkdir()
    moved = 0
    for name in ev["dirs"]:
        base = source / name
        if not base.is_dir():
            continue
        for path in base.rglob("*.md"):
            if any(part.startswith(".") for part in path.relative_to(base).parts):
                continue
            target = vault / name / path.relative_to(base)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            moved += 1
    config.init(vault, index_dirs=ev["dirs"], history_dirs=[])
    store = Store(config.load(vault))
    search = Search(store)
    # 评测集是 S23-A 时用 PowerShell 生成的，路径是反斜杠；程序统一用正斜杠。比对前先统一。
    for q in ev["questions"]:
        q["expect"] = q["expect"].replace("\\", "/")

    def rank_of(res, q) -> int | None:
        paths = [h.card.rel for h in res.hits]
        return paths.index(q["expect"]) + 1 if q["expect"] in paths else None

    top1 = top5 = layered = 0
    rows = []
    for q in ev["questions"]:
        res = search.search(q["q"], include_history=True)
        rank = rank_of(res, q)
        top1 += rank == 1
        top5 += rank is not None
        chunk_chars = len(res.hits[0].chunk.text) if res.hits else 0
        rows.append((q["id"], q["kind"], rank, chunk_chars, [len(h.chunk.text) for h in res.hits[:3]]))

    # 第二遍：默认分层（先搜生效中，没有才放宽），看分层是否按预期工作
    res_default = [search.search(q["q"]) for q in ev["questions"]]
    layer_counts = {n: sum(1 for r in res_default if r.layer == n) for n in (1, 2, 3, 4)}
    top1_d = sum(1 for q, r in zip(ev["questions"], res_default) if rank_of(r, q) == 1)
    top5_d = sum(1 for q, r in zip(ev["questions"], res_default) if rank_of(r, q) is not None)

    total = len(ev["questions"])
    # 评测集里每道题的答案卡被当作什么状态？这决定了它在默认分层的第几层才被搜到。
    answer_status = {}
    by_rel = {c.rel: c for c in store.cards()}
    for q in ev["questions"]:
        s = store.status_of(by_rel[q["expect"]])
        answer_status[s] = answer_status.get(s, 0) + 1
    all_status = {}
    for card in store.cards():
        s = store.status_of(card)
        all_status[s] = all_status.get(s, 0) + 1
    card_chars = [len(card.body_without_title()) for card in store.cards()]
    chunk_sizes = [len(c.text) for card in store.cards() for c in chunks_of(card)]
    print(f"cards indexed: {len(store.cards())}   (copied {moved} files)")
    print(f"status of all cards: {all_status}")
    print(f"status of the 24 answer cards: {answer_status}")
    print(f"chunks: {len(chunk_sizes)}   median chunk: {sorted(chunk_sizes)[len(chunk_sizes) // 2]} chars")
    print()
    print("search --all (every status at once):")
    print(f"  top-1: {top1}/{total}   top-5: {top5}/{total}")
    print("search default (active first, widen only when nothing is found):")
    print(f"  top-1: {top1_d}/{total}   top-5: {top5_d}/{total}")
    print(f"  which layer answered: {layer_counts}")
    print()
    print("size of what comes back, by question kind (first hit):")
    kinds = {}
    for qid, kind, rank, chars, top3 in rows:
        k = kinds.setdefault(kind, [0, 0, 0])
        k[0] += 1
        k[1] += rank is not None
        k[2] += chars
    for kind, (n, found, chars) in kinds.items():
        print(f"  {kind:<8} {found}/{n} found   avg first-chunk {chars // max(n, 1)} chars")
    print(f"  whole cards average: {sum(card_chars) // max(len(card_chars), 1)} chars")
    shutil.rmtree(sandbox, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
