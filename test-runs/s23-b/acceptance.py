# S23-B 验收：拿 20 张真实卡走一遍入库流程（在临时 vault 里，不碰真实库，不打印标题）
#
#   python test-runs/s23-b/acceptance.py
#
# 每一步对应计划里的验收标准：「拿 20 张现有卡当样本走一遍入库，四项检查各自拦住对应问题；
# 每次状态变化都有提交」。真实卡里有工作相关的内容，所以这里只输出计数。
import datetime as dt
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "kb" / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kb import config  # noqa: E402
from kb.store import Blocked, Draft, Flags, Invalid, Store  # noqa: E402
from make_pdf import make_pdf  # noqa: E402

# 真实卡从哪来：环境变量 KB_VAULT，或 kb 自己找 vault 的办法（--vault 之外的那几种）。不写死路径。
SOURCE = config.find_vault(os.environ.get("KB_VAULT"))
SAMPLE = 20
KIND_BY_TAG = {"决策": "事实", "踩坑": "事实", "how-to": "做法", "过程": "事实", "速查": "参考"}


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def short_title(title: str) -> str:
    """旧标题是一个句子：取第一个分句，再去掉超过 25 个汉字的部分。"""
    for mark in "：:，,；;":
        title = title.split(mark, 1)[0]
    return title.strip() or "未命名"


def kind_of(card) -> str:
    declared = str(card.meta.get("card_type") or "")
    for word, kind in KIND_BY_TAG.items():
        if word in declared:
            return kind
    return "事实"


class Tally:
    def __init__(self) -> None:
        self.blocked: Counter[str] = Counter()
        self.passed: Counter[str] = Counter()
        self.notes: list[str] = []

    def record(self, step: str, outcome: str) -> None:
        (self.blocked if outcome != "ok" else self.passed)[f"{step}: {outcome}"] += 1


def main() -> int:
    if SOURCE is None or not (SOURCE / "08_快捕").is_dir():
        print("找不到真实卡所在的 vault。请设置环境变量 KB_VAULT 指向它，例如：")
        print('  PowerShell:  $env:KB_VAULT = "D:\\path\\to\\obsidian"')
        print("  bash:        export KB_VAULT=/path/to/obsidian")
        return 2
    sandbox = Path(tempfile.mkdtemp(prefix="kb-accept-"))
    vault = sandbox / "vault"
    vault.mkdir()
    git(vault, "init", "-q")
    for key, value in (("user.name", "accept"), ("user.email", "accept@invalid"), ("commit.gpgsign", "false"), ("core.autocrlf", "false")):
        git(vault, "config", key, value)
    source_cards = sorted((SOURCE / "08_快捕").glob("*.md"))[:SAMPLE]
    assert len(source_cards) == SAMPLE, f"只找到 {len(source_cards)} 张源卡"
    frozen = vault / "08_快捕"
    frozen.mkdir()
    for path in source_cards:
        shutil.copyfile(path, frozen / path.name)
    config.init(vault, index_dirs=["09_知识卡", "08_快捕"])
    git(vault, "add", "-A")
    git(vault, "commit", "-q", "-m", "放入 20 张旧卡")
    baseline = int(git(vault, "rev-list", "--count", "HEAD"))

    store = Store(config.load(vault), today=dt.date(2026, 11, 26))
    tally = Tally()
    mutations = 0  # 每成功一次写入或状态变化加一，最后要和提交数对上

    class Stopped:
        """被检查拦住了，没有写入。"""

        def __init__(self, exc: Blocked) -> None:
            self.rules = sorted({rep.name for _, reports in exc.items for rep in reports if not rep.ok})

    def attempt(step: str, action):
        """执行一次写入或变化。成功就记账并返回结果；被拦返回 Stopped（不计账，因为什么都没写）。"""
        nonlocal mutations
        try:
            result = action()
        except Blocked as exc:
            return Stopped(exc)
        mutations += 1
        return result

    def expect_blocked(label: str, action) -> None:
        """这一步应该被拦住。没拦住就是缺陷，记下来；意外写进去的那一次也已经由 attempt 计入对账。"""
        outcome = attempt(label, action)
        if isinstance(outcome, Stopped):
            tally.blocked[f"{label}（{'/'.join(outcome.rules)}）"] += 1
        else:
            tally.notes.append(f"!! {label} 没有被拦住")
    old = store.cards()
    assert len(old) == SAMPLE and all(store.status_of(c) == "历史" for c in old)
    proposals = []
    for card in old:
        body = card.body_without_title()
        draft = Draft(title=card.title, body=body, kind=kind_of(card), domain="测试")
        result = attempt("原样提议", lambda d=draft: store.propose(d))
        if isinstance(result, Stopped):
            tally.record("原样提议", "被拦（" + "/".join(result.rules) + "）")
        else:
            proposals.append((card, draft, result))
            tally.record("原样提议", "ok")

    # ---- 第二步：标题改短后再提议，通过的那些收下。
    rewritten = []
    for card, draft, _ in proposals:
        short = short_title(card.title)
        if len(short) > 25:
            tally.record("改短标题", "仍超长，跳过")
            continue
        fixed = Draft(**{**draft.__dict__, "title": short})
        result = attempt("改短后提议", lambda: store.propose(fixed))
        if isinstance(result, Stopped):
            tally.record("改短后提议", "被拦（" + "/".join(result.rules) + "）")
            continue
        tally.record("改短后提议", "ok")
        rewritten.append((card, fixed, result))

    # ---- 第三步：直接写入新卡。和冻结区的旧卡重复，应该被查重拦住。
    for card, fixed, _ in rewritten:
        result = attempt("直接写入", lambda f=fixed: store.note(f))
        assert isinstance(result, Stopped) and "重复" in result.rules, "和旧卡重复的内容应该被查重拦住"
        tally.blocked["直接写入（重复）"] += 1

    # ---- 第四步：用重写的方式收下。这是旧卡「捞」进正库的正规路径。
    accepted = []
    for card, fixed, proposal in rewritten:
        _, commit = store.review_accept([Path(proposal.rel).stem], Flags(supersede=card.rel))
        mutations += 1
        accepted.append((card, fixed, commit))
        tally.record("重写收下", "ok")

    # ---- 第五步：状态流转。每一步都要有提交。
    first = accepted[0][1].title
    path = next(c for c in store.cards() if c.rel.startswith("09_知识卡"))
    steps = [("转正", "生效中"), ("存疑", "存疑"), ("恢复", None), ("存疑", "存疑"), ("归档", "历史")]
    for name, target in steps:
        store.transition(path.rel, target if target else store.restore_target(path.rel))
        mutations += 1
        tally.record("状态流转 " + name, "ok")
    try:
        store.transition(path.rel, "生效中")
        raise AssertionError("历史卡不该能直接转正")
    except Invalid:
        tally.record("历史卡直接转正", "被拒绝")

    # ---- 第六步：四项检查各自拦住对应的问题（真实卡里没有附件，这一项用人工加的附件）。
    good = Draft(title="验收用的卡", body="内容足够长，能通过检查。", kind="事实", domain="测试")
    expect_blocked("文体：标题是句子", lambda: store.note(Draft(**{**good.__dict__, "title": old[0].title})))
    expect_blocked("格式：做法缺适用条件", lambda: store.note(Draft(**{**good.__dict__, "kind": "做法"})))
    # 敏感样本：要从全部源卡里找一张正文含「非回环」地址的。回环地址（127.0.0.1）不算敏感，程序放行是对的。
    address = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")
    real_hits = [p for p in sorted((SOURCE / "08_快捕").glob("*.md"))
                 if [h for h in address.findall(re.sub(r"(?s)^---\n.*?\n---\n", "", p.read_text(encoding="utf-8"), count=1))
                    if h not in ("127.0.0.1", "0.0.0.0")]]
    if real_hits:
        body = re.sub(r"(?s)^---\n.*?\n---\n", "", real_hits[0].read_text(encoding="utf-8"), count=1)
        body = "\n".join(line for line in body.splitlines() if not line.startswith("# "))
        origin = f"真实卡 {len(real_hits)} 张中的 1 张"
    else:
        body, origin = "服务器在 192.0.2.10，端口 6000。", "测试地址（源卡里没有）"
    expect_blocked("敏感：" + origin, lambda: store.note(Draft(title="带地址的验收卡", body=body, kind="事实", domain="测试")))
    expect_blocked("敏感：提议里也要先确认", lambda: store.propose(Draft(title="带地址的提议", body=body, kind="事实", domain="测试")))
    # 重复样本：一张确实已经重写进正库的卡。
    existing = accepted[0][1]
    expect_blocked("重复：和已有的卡同一件事", lambda: store.note(Draft(**{**existing.__dict__})))
    (vault / "09_知识卡" / "assets").mkdir(exist_ok=True)
    make_pdf(vault / "09_知识卡" / "assets" / "scanned.pdf")
    expect_blocked("附件：扫描件没有文字层", lambda: store.note(Draft(title="附件验收", body="见 [手册](assets/scanned.pdf)。", kind="事实", domain="测试")))
    expect_blocked("附件：图片没写说明", lambda: store.note(Draft(title="附件验收", body="![](assets/x.png)", kind="事实", domain="测试")))
    make_pdf(vault / "09_知识卡" / "assets" / "real.pdf", "This is a test document with enough words to pass the threshold check.")
    result = store.note(Draft(title="附件验收", body="见 [手册](assets/real.pdf) 和 ![接线图](assets/x.png)。", kind="事实", domain="测试"))
    mutations += 1
    tally.record("附件：齐全时通过", "ok（图片本机缺失只提示）" if any("可能尚未同步" in w for r in result.reports for w in r.warnings) else "ok")

    # ---- 对账：每次成功的写入或变化都对应一次提交，工作区干净。
    commits = int(git(vault, "rev-list", "--count", "HEAD"))
    # assets/ 是这个验收脚本自己放测试 PDF 的地方，不是程序写的，不算程序不干净。
    leftover = [line for line in git(vault, "status", "--porcelain").splitlines() if "assets/" not in line]
    clean = not leftover
    counts = store.counts()
    superseded = sum(1 for c in old if store.resolve(c.rel).meta.get("superseded_by"))

    print(f"样本：真实旧卡 {SAMPLE} 张，放进冻结区当历史卡")
    print("\n各步骤的结果：")
    for line in sorted(tally.passed) + sorted(tally.blocked):
        n = tally.passed[line] or tally.blocked[line]
        print(f"  {n:>3}  {line}")
    for note in tally.notes:
        print("  " + note)
    print("\n对账：")
    print(f"  成功的写入和状态变化：{mutations}")
    print(f"  提交数：{commits - baseline}（另有 1 次放入旧卡的基线提交）")
    print(f"  每次变化都有提交：{'是' if commits - baseline == mutations else '否'}")
    print(f"  工作区干净：{'是' if clean else '否 ' + ' '.join(leftover)}")
    print(f"  重写并标成历史的旧卡：{superseded} 张")
    print(f"  最后的状态：{' · '.join(f'{k} {v}' for k, v in counts.items())}")
    leftover = len(store.pending())
    print(f"  收件箱里剩下的提议：{leftover}")
    ok = commits - baseline == mutations and clean and superseded == len(accepted) and not tally.notes
    print("\n结论：" + ("通过" if ok else "没通过"))
    print("临时目录：" + str(sandbox))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
