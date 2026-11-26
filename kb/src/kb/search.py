"""检索：属性过滤 → 召回 → 重排 → 固定返回数量。

检索单位是「块」，不是整张卡：标题加开头算一块，之后每个小节各一块。
查询命中哪块就返回哪块，所以搜到的直接是能用的那一小段。

计分沿用 S23-A 实测里表现好的规则（标题加权、正文计数封顶、整串命中加分），
切词用中文二元组，不依赖分词库。第一版直接在内存里扫描：131 篇 2 毫秒，
上万张也在百毫秒量级，建索引的复杂度现在换不来收益。
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

from .card import HEADING_RE, Card
from .config import Config
from .store import Invalid, Store

RELATED = "相关"
TITLE_HIT = 3        # 查询词在卡标题里
HEADING_HIT = 2      # 查询词在小节标题里
BODY_CAP = 3         # 查询词在块正文里：计次，封顶
PHRASE_HIT = 5       # 整个查询原样出现
VARIANT_BONUS = 2    # 多个检索变体各自独立命中
# 下面几个是「重排时的微调」，都明显小于标题命中一次的 3 分，免得信号压过内容本身的相关度。
OVERVIEW_LIFT = 1.0  # 领域总览卡
PROVEN_LIFT = 1.0    # 已转正的卡，比尚未转正的略占优
CALL_LIFT = 0.2      # 被返回过，封顶 6 次
VALID_LIFT = 0.5     # 被验证有效过，封顶 4 次

_ASCII = re.compile(r"[a-z0-9][a-z0-9_+.\-]*")
_CJK = re.compile(r"[\u4e00-\u9fff]+")
_YEAR = re.compile(r"^(19|20)\d{2}$")
_STRIP = re.compile(r"[^0-9a-z\u4e00-\u9fff]")
_UNSET = object()   # 区分「调用方没传 signals」和「调用方明确传了 None」


def tokens(text: str) -> list[str]:
    """英文词、型号、地址、日期这类带连字符的整体、中文二元组。

    单独出现的四位年份（2026）不算：它会命中每一张卡。
    带连字符的整体（2026-11-26、SO_REUSEADDR、0x23020028）按一个记号算，精确匹配。
    """
    low = text.lower()
    out = [t for t in _ASCII.findall(low) if not _YEAR.match(t)]
    for run in _CJK.findall(low):
        out += [run[i:i + 2] for i in range(len(run) - 1)]
    return out


def squash(text: str) -> str:
    """去掉所有非字母数字汉字的字符，用来判断「整个查询原样出现」。"""
    return _STRIP.sub("", text.lower())


@dataclass
class Chunk:
    card: Card
    index: int            # 第几块，0 是开头
    heading: str          # 小节标题；开头那块是空
    text: str             # 这一块的正文
    searchable: bool = True   # 「相关」那种只有链接的小节不参与检索，但读卡时能读到
    low: str = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.low = self.text.lower()


def chunks_of(card: Card) -> list[Chunk]:
    """把一张卡拆成块。二、三级小节都算边界：旧卡常用三级小节，不算的话整张卡就是一块。

    「相关」那一节也切出来（读卡时要能读到），但标成不参与检索：里面是链接，不是内容。
    """
    body = card.body_without_title()
    boundaries = [(m.start(), m.group(2).strip()) for m in HEADING_RE.finditer(body) if len(m.group(1)) in (2, 3)]
    out = [Chunk(card, 0, "", body[: boundaries[0][0]].strip() if boundaries else body.strip())]
    for number, (start, heading) in enumerate(boundaries, 1):
        end = boundaries[number][0] if number < len(boundaries) else len(body)
        out.append(Chunk(card, number, heading, body[start:end].strip(), searchable=heading != RELATED))
    return out


@dataclass
class Hit:
    card: Card
    status: str
    chunk: Chunk
    score: float
    calls: int          # 被返回过几次
    valid: int          # 被验证有效几次
    exact: bool         # 是不是正常命中（不是「相近，不是命中」）

    def as_dict(self) -> dict:
        return {"path": self.card.rel, "title": self.card.title, "status": self.status,
                "kind": self.card.meta.get("kind"), "domain": self.card.meta.get("domain"),
                "heading": self.chunk.heading, "text": self.chunk.text,
                "score": round(self.score, 1), "calls": self.calls, "valid": self.valid, "exact": self.exact}


@dataclass
class Result:
    hits: list[Hit]
    layer: int          # 在第几层找到的：1 生效中，2 加候选，3 加历史，4 没有
    widened_to: str = ""    # 放宽到了哪里，给输出用
    nearby: list[Hit] = field(default_factory=list)   # 第 4 层：最接近的几条，不算命中
    more: int = 0      # 另有多少条相关度较低的

    @property
    def found(self) -> bool:
        return bool(self.hits)


class Search:
    def __init__(self, store: Store, signals=None, today: dt.date | None = None):
        self.store = store
        self.cfg: Config = store.cfg
        self.today = today or dt.date.today()
        self.signals = signals or None  # 不传或传 False 都不记录使用信号

    def _pool(self) -> list[tuple[Chunk, str]]:
        out = []
        for card in self.store.cards():
            status = self.store.status_of(card)
            for chunk in chunks_of(card):
                if chunk.searchable:
                    out.append((chunk, status))
        return out

    def _score(self, chunk: Chunk, query_tokens: list[str], phrase: str, title_low: str) -> tuple[float, int, bool]:
        """返回（分数，命中了几个不同的查询词，整个查询是否原样出现）。"""
        score = 0.0
        hit = 0
        body_low, heading_low = chunk.low, chunk.heading.lower()
        for token in set(query_tokens):
            anywhere = False
            if token in title_low:
                score += TITLE_HIT
                anywhere = True
            if token in heading_low:
                score += HEADING_HIT
                anywhere = True
            count = body_low.count(token)
            if count:
                score += min(count, BODY_CAP)
                anywhere = True
            hit += anywhere
        whole = len(phrase) >= 4 and phrase in squash(chunk.text)
        if whole:
            score += PHRASE_HIT
        return score, hit, whole

    def _answers(self, hit: int, total: int, whole: bool) -> bool:
        """命中的词够多才算「答了这个问题」。

        只要有一个词沾上就算命中的话，「暗物质的观测方法」会因为一个「方法」命中「自媒体赚钱」那张卡，
        然后被当成答案返回。S23-C 验收里 5 个没有答案的问题，4 个被这样答错了。
        用 24 道有答案的题和这 5 个反例量过：门槛在三分之一处，误答从 4 个降到 0，
        有答案的题一道没丢。没到门槛的不丢，归到「相近」，标明不是答案。
        整个查询原样出现的不受门槛限制。
        """
        return whole or hit * 3 >= total

    def search(self, query: str, *, domain: str | None = None, kind: str | None = None, limit: int = 5,
               variants: list[str] | None = None, include_history: bool = False, signals=_UNSET) -> Result:
        """生效中和候选一起排序；只有被搁置的（存疑、历史）留到第二层，且只在第一层空手时才找。

        signals 不传就用构造时的那个；传 False 表示这次不要记录任何使用信号。
        """
        if self.cfg.semantic:
            # 接口留在这里，模型那部分还没接。打开开关的人会得到明确的回答，而不是被悄悄忽略。
            raise Invalid("配置里打开了语义检索（semantic = true），但这一版还没接上模型。"
                          "S23-A 实测它在现有的卡上没有提升；要用的话请把它关掉（删掉那一行即可）。")
        if signals is _UNSET:
            signals = self.signals
        elif signals is False:
            signals = None
        if limit < 1:
            raise ValueError("返回数量必须大于 0")
        pool = self._pool()
        # 按领域或性质过滤前先看看这个范围里有没有卡。一张都没有是数据没整理，不是知识库缺东西，
        # 直接说清楚，别记成缺口。
        if domain and not any(str(c.card.meta.get("domain") or "") == domain for c, _ in pool):
            known = sorted({str(c.card.meta.get("domain")) for c, _ in pool if c.card.meta.get("domain")})
            raise Invalid(f"没有一张卡标着领域「{domain}」。现在有的领域：" + ("、".join(known) or "无"))
        if kind and not any(str(c.card.meta.get("kind") or "") == kind for c, _ in pool):
            raise Invalid(f"没有一张卡是「{kind}」。")
        if domain:
            pool = [(c, s) for c, s in pool if str(c.card.meta.get("domain") or "") == domain]
        if kind:
            pool = [(c, s) for c, s in pool if str(c.card.meta.get("kind") or "") == kind]

        queries = [query, *(v.strip() for v in (variants or []) if v.strip())]
        scored: dict[int, list[tuple[float, int, Chunk, str]]] = {}
        # 「相近，不是答案」有两个来源，都要比完全没有强，但都不够格当答案：
        #   1. 命中了词，但没到门槛（「暗物质的观测方法」只命中了一个「方法」）
        #   2. 一个词都没命中，但有相当一部分字出现（问「合上盖子屏幕不亮」，卡里写的是「合盖后远程白屏」）
        # 两种各记一个数，最后谁的覆盖率高谁排前面。
        loose: dict[int, tuple[float, Chunk, str]] = {}
        for q in queries:
            q_tokens = [t for t in tokens(q) if t]
            if not q_tokens:
                continue
            phrase = squash(q)
            total = len(set(q_tokens))
            singles = {ch for t in q_tokens for ch in t}
            for chunk, status in pool:
                s, hit, whole = self._score(chunk, q_tokens, phrase, chunk.card.title.lower())
                if s > 0:
                    if self._answers(hit, total, whole):
                        scored.setdefault(id(chunk), []).append((s, len(q_tokens), chunk, status))
                    elif hit / total > loose.get(id(chunk), (0.0, chunk, status))[0]:
                        loose[id(chunk)] = (hit / total, chunk, status)
                    continue
                haystack = chunk.low + chunk.heading.lower() + chunk.card.title.lower()
                touches = sum(1 for ch in singles if ch in haystack)
                # 只沾了字的要占到一半以上才算相近。只对上一个字（「搭环境」对上「冻屏」卡里的「境」）
                # 不是相近，列出来只会误导。查询太短时也不做：一个字命中到处都是。
                if len(singles) >= 3 and touches * 2 >= len(singles) and touches / len(singles) > loose.get(id(chunk), (0.0, chunk, status))[0]:
                    loose[id(chunk)] = (touches / len(singles), chunk, status)

        def best(entries: list[tuple[float, int, Chunk, str]]) -> tuple[float, Chunk, str]:
            top = max(entries, key=lambda e: e[0])
            boost = VARIANT_BONUS * (len(entries) - 1)     # 多个变体各自独立命中
            return top[0] + boost, top[2], top[3]

        ranked = [best(e) for e in scored.values()]
        # 分两层。生效中和候选一起参与排序：候选是「还没被验证」，不是「不该被搜到」。
        # S23-C 评测发现，把候选留到放宽那层，会让 36 张生效中的卡挡住 94 张候选，答非所问。
        # 被明确搁置的（存疑、历史）才留到第二层，只在第一层完全没有结果时才去找。
        ACTIVE, CANDIDATE, DOUBT, HISTORY = "生效中", "候选", "存疑", "历史"
        cumulative = [
            ((ACTIVE, CANDIDATE), ""),
            ((ACTIVE, CANDIDATE, DOUBT, HISTORY), f"{DOUBT}和{HISTORY}"),
        ]
        if include_history:
            cumulative = [((ACTIVE, CANDIDATE, DOUBT, HISTORY), "")]
        result = Result([], len(cumulative) + 1)
        for number, (states, added) in enumerate(cumulative, 1):
            picked = [(s, c, st) for s, c, st in ranked if st in states]
            if not picked:
                continue
            result.layer = number
            result.widened_to = added
            result.hits = self._rank(picked, limit, signals, query)
            cards_found = {chunk.card.rel for _, chunk, _ in picked}
            result.more = max(0, len(cards_found) - len(result.hits))
            if signals is not None:
                signals.record_asked(query)
                # 这个问题以前没找到过答案，现在找到了：从缺口里划掉
                signals.resolve_gap(query)
                for hit in result.hits:
                    signals.record_returned(hit.card.rel, query)
            return result

        # 两层都没有够格的答案。列出最接近的几条，明确不算命中。
        # 它们不记成「被返回过」：那会让排序以为这些卡有用，是假信号。
        nearest = sorted(loose.values(), key=lambda e: (-e[0], e[1].card.rel))[:3]
        result.nearby = [Hit(chunk.card, status, chunk, cover, 0, 0, False) for cover, chunk, status in nearest]
        if signals is not None:
            # 反复问却始终找不到，是最该注意的情况
            signals.record_gap(query, signals.record_asked(query))
        return result

    def _rank(self, picked, limit: int, signals, query: str) -> list[Hit]:
        calls = dict(signals.calls()) if signals is not None else {}
        order = {"生效中": 0, "候选": 1, "存疑": 2, "历史": 3}

        def key(item):
            score, chunk, status = item
            card = chunk.card
            valid = int(card.meta.get("valid_count") or 0)
            # 信号只做微调，不能压过内容本身的相关度：标题正中要害的卡，不该输给被验证过几次但文不对题的卡。
            overview = 1 if card.meta.get("overview_for") else 0
            proven = 1 if status == "生效中" else 0
            lift = (OVERVIEW_LIFT * overview + PROVEN_LIFT * proven
                    + CALL_LIFT * min(calls.get(card.rel, 0), 6) + VALID_LIFT * min(valid, 4))
            return (-(score + lift), order[status], card.rel, chunk.index)

        seen, out = set(), []
        for score, chunk, status in sorted(picked, key=key):
            if chunk.card.rel in seen:
                continue  # 一张卡只出现一次，带它最相关的那一块
            seen.add(chunk.card.rel)
            out.append(Hit(chunk.card, status, chunk, score, calls.get(chunk.card.rel, 0),
                           int(chunk.card.meta.get("valid_count") or 0), True))
            if len(out) >= limit:
                break
        return out
