"""수치 가이던스 규칙 추출기 (G-1). 예전 저장소 services/guidance.py의 규칙 엔진을 옮겼다(LLM 경로 제외).

Forward-guidance extraction: deterministic rule engine.

Every item keeps the verbatim quote and its character span so the UI can highlight it,
and every LLM item must be grounded in the source text (no quote -> dropped).
"""
from __future__ import annotations

import hashlib
import json
import logging
import re

from .metrics import KEYWORD_ORDER, METRICS, label

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------------------
# sentence splitting
# ---------------------------------------------------------------------------------------
_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(\[])|\n+|(?<=:)\s+(?=[A-Z])|\s/\s/\s")   # " / / " = 표의 칸 경계


def sentences(text: str) -> list[tuple[int, int, str]]:
    out, pos = [], 0
    for m in list(_SPLIT.finditer(text)) + [None]:
        end = m.start() if m else len(text)
        raw = text[pos:end]
        s = raw.strip()
        if len(s) > 8:
            st = pos + (len(raw) - len(raw.lstrip()))
            out.append((st, st + len(s), s))
        pos = m.end() if m else len(text)
    return out


# ---------------------------------------------------------------------------------------
# cues, timeframe, basis
# ---------------------------------------------------------------------------------------
_FWD = re.compile(
    r"\b(expect(?:s|ed|ing)?|anticipat(?:e|es|ed|ing)|outlook|guidance|guid(?:e|ing)|forecast(?:s|ing)?|"
    r"project(?:s|ed|ing)?|we see|target(?:ing|s)?|plan(?:s)? to|will be|should be|to be in the range|"
    r"is likely|estimate(?:s|d)?)\b", re.I)
_PAST_ONLY = re.compile(
    r"\b(was|were|grew|came in|reported|delivered|achieved|ended the quarter|increased|decreased|rose|fell|declined|"
    r"contributed|totaled|totalled|generated|included|recorded|previously disclosed|compared (?:with|to)|"
    r"for the (?:quarter|year|three months|six months|nine months|twelve months|fiscal year) ended|year[- ]over[- ]year|"
    r"up \d|down \d)\b", re.I)
# "ahead of expectations", "lower than expected": a result versus the plan, not a forecast
_NOT_FWD = re.compile(r"\b(?:than|as|of|ahead of|below|above|in line with|exceed(?:ed|ing)?|beat|beating|versus|vs\.?)[\s-]+"
                      r"(?:our\s+|the\s+)?(?:prior\s+)?expect(?:ed|ations?)\b|\bexpectations?\b", re.I)
_SKIP = re.compile(r"will be recognized|remaining performance obligation|\bRPO\b|bookings|backlog|par value|"
                   r"\bdividends?\b|repurchase|buyback|to reflect\b|special charges?|legal settlement|"
                   r"impact from leap year|reflects a loss|exclud(?:es|ing) an? (?:expected|estimated)|"
                   r"incremental (?:sales|revenue)|expected to contribute|"
                   r"(?:net sales|revenue|operating income|eps)\s*\d?\s*:\s*\$\s*\d|eps includes|"
                   r"guidance by \$|"
                   r"(?:estimates?|expects?) an? [\w\s-]{0,30}?(?:headwind|tailwind) of|"
                   r"shares authorized|issued and outstanding|weighted[- ]average shares", re.I)


def _fwd(s: str) -> bool:
    return bool(_FWD.search(_NOT_FWD.sub(" ", s)))


_TABLE_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _table_row(s: str) -> bool:
    """Financial-statement rows: many numbers, few words."""
    nums = len(_TABLE_NUM.findall(s))
    words = len(re.findall(r"[A-Za-z]{3,}", s))
    return s.count("—") >= 2 or (nums >= 5 and words < nums * 1.5)

_ORD = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4}
_Q_WORD = re.compile(r"\b(first|second|third|fourth|1st|2nd|3rd|4th)\s+(?:fiscal\s+)?quarter(?:\s+of\s+(?:fiscal\s+(?:year\s+)?)?(?:FY)?\s*'?(\d{2,4}))?", re.I)
_Q_CODE = re.compile(r"\bQ([1-4])\s*(?:FY|F)?\s*'?(\d{2,4})?\b", re.I)
_Q_REL = re.compile(r"\b(next|coming|current|this|upcoming)\s+(?:fiscal\s+)?quarter\b", re.I)
_FY = re.compile(
    r"\b(?:full[- ]year(?:\s+(?:of\s+)?(?:fiscal\s+)?'?(\d{4}))?|for the (?:full )?(?:fiscal )?year(?:\s+(\d{4}))?|annual|fiscal(?: year)?\s*'?(\d{2,4})|FY\s*'?(\d{2,4})|"
    r"calendar(?: year)?\s*(\d{4})|(\d{4})\s+(?:outlook|guidance)|(?:in|for|during|through) (20\d{2}))\b", re.I)
_HALF = re.compile(r"\b(second half|first half|H1|H2|back half)\b", re.I)


def _year(s: str | None) -> int | None:
    if not s:
        return None
    y = int(s)
    return 2000 + y if y < 100 else y


_BARE_YEAR = re.compile(r"\b(20[2-3]\d)\s+(?:full[- ]year\s+)?(?:capital|cash capital|total|revenue|net sales|operating|"
                        r"expenses|adjusted|diluted|eps|earnings|capex|gross|free cash|outlook|guidance)", re.I)
_COMPARED = re.compile(r"\b(?:compared (?:with|to)|versus|vs\.)\b", re.I)


def timeframe(s: str) -> dict | None:
    s = _COMPARED.split(s)[0]          # "compared with $15.3 billion in first quarter 2024" 는 기준 기간이다
    tf = _timeframe(s)
    if tf is None:
        m = _BARE_YEAR.search(s)
        if m:
            return {"period_type": "FY", "fiscal_year": int(m.group(1)), "text": m.group(0)}
    return tf


def _timeframe(s: str) -> dict | None:
    if _HALF.search(s):
        return {"period_type": "H", "text": _HALF.search(s).group(0)}
    m = _Q_WORD.search(s)
    if m:
        return {"period_type": "Q", "quarter": _ORD[m.group(1).lower()], "fiscal_year": _year(m.group(2)),
                "text": m.group(0)}
    m = _Q_CODE.search(s)
    if m:
        return {"period_type": "Q", "quarter": int(m.group(1)), "fiscal_year": _year(m.group(2)), "text": m.group(0)}
    m = _Q_REL.search(s)
    if m:
        rel = "next" if m.group(1).lower() in ("next", "coming", "upcoming") else "current"
        return {"period_type": "Q", "relative": rel, "text": m.group(0)}
    m = _FY.search(s)
    if m:
        y = next((g for g in m.groups() if g), None)
        if y is None:
            m2 = re.search(r"\bFY\s*'?(\d{2,4})\b|\bfiscal(?: year)?\s*'?(\d{4})\b", s, re.I)
            if m2:
                y = m2.group(1) or m2.group(2)
        return {"period_type": "FY", "fiscal_year": _year(y), "text": m.group(0)}
    return None


def basis(s: str) -> str:
    low = s.lower()
    if re.search(r"non[- ]?gaap|adjusted|excluding|\bcore\b", low):
        return "non-GAAP"
    if re.search(r"\bgaap\b|\breported basis|\bdiluted net (?:earnings|income) per share", low):
        return "GAAP"
    return "unspecified"


# ---------------------------------------------------------------------------------------
# numbers
# ---------------------------------------------------------------------------------------
_NUM = re.compile(
    r"(?P<cur>\$)?\s?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s*(?P<scale>billion|million|thousand)\b|(?P<sc2>bn|B|M|K)\b)?"
    r"\s*(?P<pct>%|percent\b|percentage points?\b|basis points?\b|bps\b)?")
_SCALE = {"billion": 1e9, "bn": 1e9, "b": 1e9, "million": 1e6, "m": 1e6, "thousand": 1e3, "k": 1e3}
_RANGE_JOIN = re.compile(r"^\s*(?:to|-|–|—|and|through)\s*$", re.I)
_PM = re.compile(r"(?:plus or minus|\+/-|±)\s*(\d+(?:\.\d+)?)\s*(%|percent|basis points?|bps)", re.I)
_NEG = re.compile(r"\b(decline|decrease|down|lower|contract|shrink)\w*", re.I)
_GROWTH = re.compile(r"\b(grow|growth|increase|up|rise|decline|decrease|down|year[- ]over[- ]year|y/y|yoy)\w*", re.I)


def _tokens(seg: str) -> list[dict]:
    toks = []
    for m in _NUM.finditer(seg):
        raw = m.group("num")
        v = float(raw.replace(",", ""))
        pct = (m.group("pct") or "").lower()
        scale = (m.group("scale") or m.group("sc2") or "").lower()
        cur = bool(m.group("cur"))
        # skip years, quarter numbers and other bare integers
        if not cur and not pct and not scale:
            continue
        if not cur and not pct:                 # "300 million customers": 금액은 $가 붙어야 한다
            in_range = bool(toks) and toks[-1]["typ"] == "usd" and \
                re.fullmatch(r"\s*(?:-|–|—|to|and)\s*", seg[toks[-1]["end"]: m.start()], re.I) is not None
            if not in_range:                    # "$53.5-56.5 billion" 의 뒤 숫자는 인정
                continue
        if re.search(r"\bby\s*\$?\s*$", seg[max(0, m.start() - 6): m.start()], re.I):
            continue                            # "raises guidance by $200M" 의 증가폭은 가이던스 값이 아니다
        if pct.startswith(("basis", "bps")):
            typ, v = "pct", v / 100
        elif pct:
            typ = "pct"
        else:
            typ = "usd"
            v *= _SCALE.get(scale, 1)
        toks.append({"v": v, "typ": typ, "scaled": bool(scale), "start": m.start(), "end": m.end(),
                     "bps": pct.startswith(("basis", "bps"))})
    # scale propagation: "$4.2 to $4.4 billion"
    for a, b in zip(toks, toks[1:]):
        if a["typ"] == b["typ"] == "usd" and not a["scaled"] and b["scaled"] and \
                _RANGE_JOIN.match(seg[a["end"]: b["start"]].replace("$", "")):
            a["v"] *= _infer_scale(seg[b["start"]: b["end"]])
            a["scaled"] = True
    return toks


def _infer_scale(tok_text: str) -> float:
    m = _NUM.search(tok_text)
    s = ((m.group("scale") or m.group("sc2") or "") if m else "").lower()
    return _SCALE.get(s, 1)


_LMH = re.compile(r"\b(low|mid|high)[- ](\d{1,2})0?s?\s*(?:%|percent)", re.I)
_LMH_RANGE = {"low": (1, 3), "mid": (4, 6), "high": (7, 9)}


def parse_values(seg: str, metric: str, ctx: str) -> dict | None:
    kind_m = METRICS[metric]["kind"]
    m = _LMH.search(seg)
    if m:                                       # "mid-30% range" -> 34~36, "high-teens" 는 제외
        base = int(m.group(2))
        base = base * 10 if base < 10 else base
        a, b = _LMH_RANGE[m.group(1).lower()]
        lo, hi = base + a, base + b
        is_growth = kind_m in ("amount", "per_share")
        return {"kind": "growth_yoy" if is_growth else "ratio", "low": float(lo), "high": float(hi),
                "mid": (lo + hi) / 2, "unit": "%", "pm": False}
    toks = _tokens(seg)
    pm = _PM.search(seg)
    toks = [t for t in toks if not (pm and pm.start() <= t["start"] < pm.end())]
    if not toks:
        return None
    is_growth = kind_m in ("amount", "per_share") and bool(_GROWTH.search(seg)) and \
        any(t["typ"] == "pct" for t in toks) and not any(t["typ"] == "usd" for t in toks)
    want = "pct" if (kind_m == "ratio" or is_growth) else "usd"
    cand = [t for t in toks if t["typ"] == want and not t["bps"]]
    if not cand:
        return None
    first = cand[0]
    low = high = first["v"]
    if len(cand) > 1:
        between = seg[first["end"]: cand[1]["start"]].replace("$", "")
        if _RANGE_JOIN.match(between):
            high = cand[1]["v"]
    if kind_m == "amount" and want == "usd" and max(low, high) < 1e5:
        return None  # "$5" for an amount metric is almost certainly not the guided level
    if kind_m == "per_share" and max(low, high) > 1e3:
        return None
    if pm and low == high:
        tol = float(pm.group(1))
        unit = pm.group(2).lower()
        if unit.startswith(("basis", "bps")):
            low, high = low - tol / 100, high + tol / 100
        elif want == "pct" and kind_m == "ratio":
            low, high = low - tol, high + tol
        else:
            low, high = low * (1 - tol / 100), high * (1 + tol / 100)
    if is_growth and _NEG.search(seg) and low > 0:
        low, high = -high, -low
    low, high = sorted((low, high))
    unit = "%" if want == "pct" else ("USD/share" if kind_m == "per_share" else "USD")
    return {"kind": "growth_yoy" if is_growth else ("ratio" if kind_m == "ratio" else "level"),
            "low": round(low, 6), "high": round(high, 6), "mid": round((low + high) / 2, 6), "unit": unit,
            "pm": bool(pm)}


# ---------------------------------------------------------------------------------------
# metric mentions
# ---------------------------------------------------------------------------------------
def _kw_regex() -> list[tuple[str, re.Pattern]]:
    out = []
    for key in KEYWORD_ORDER:
        kws = sorted(METRICS[key]["keywords"], key=len, reverse=True)
        out.append((key, re.compile(r"\b(" + "|".join(re.escape(k) for k in kws) + r")\b", re.I)))
    return out


_KW = _kw_regex()


def metric_mentions(s: str) -> list[tuple[int, int, str]]:
    taken: list[tuple[int, int, str]] = []
    for key, rx in _KW:
        for m in rx.finditer(s):
            if any(not (m.end() <= a or m.start() >= b) for a, b, _ in taken):
                continue
            taken.append((m.start(), m.end(), key))
    return sorted(taken)


_NOT_SEGMENT = {"Total", "Our", "The", "We", "GAAP", "Non", "Company", "Consolidated", "Net", "Gross", "Operating",
                "Full", "Fiscal", "Quarterly", "Annual", "First", "Second", "Third", "Fourth", "Q1", "Q2", "Q3", "Q4",
                "Group", "Overall", "Firmwide", "Diluted", "Adjusted", "Core", "Worldwide", "Revenue", "Revenues",
                "This", "That", "In", "For", "And", "As", "On", "At", "To", "With", "Expect", "Expected",
                # metric words themselves (table rows such as "Earnings per Share (non-GAAP) $22.50 to $24.00")
                "Earnings", "Per", "Share", "EPS", "Income", "Interest", "Expense", "Expenses", "Margin", "Margins",
                "Capital", "Expenditures", "Pre-tax", "Pretax", "Reported", "Non-GAAP", "Tax", "Rate", "Cash", "Flow",
                "Free", "Effective", "Other", "Sales", "Cost", "Costs", "Of", "Excluding", "Ex",
                "Increased", "Raised", "Lowered", "Reaffirmed", "Updated", "Narrowed", "Also", "Based", "Opened",
                "Benefited", "Leverage", "Growth", "Guidance", "Outlook", "Company", "Looking", "Ahead", "Reported"}
_SEG = re.compile(r"((?:[A-Z][A-Za-z&+\-]*\s+){1,3})(?=(?:segment\s+)?(?:revenue|revenues|sales|operating income|"
                  r"operating margin|gross margin|margin|net interest income)\b)")


_ALLOWED_CAPS = re.compile(r"^(?:Q[1-4]|FY\d*|H[12]|GAAP|COGS|EPS|USD|FX|CapEx|Capex|January|February|March|April|May|"
                           r"June|July|August|September|October|November|December|I|Looking|Turning|Now|So|And|But|"
                           r"Overall|Total|Our|We|This|That|For|In|As|On|At|To|With|Given|Next|Fiscal|Full)$")


_SEG_CUE = re.compile(r"\b(subscription (?:&|and) support|professional services|data center|gaming|automotive|AWS|"
                      r"advertising|cloud|international|north america|sam'?s club|walmart u\.s\.|flipkart|"
                      r"[A-Z][\w&]* segment)\b", re.I)


def segment_of(quote: str) -> str | None:
    """회사 전체가 아닌 부문 가이던스면 부문 이름. 지표 바로 앞 40자 안의 분명한 부문 표현만 본다(12-10 검토: 동사·회사명 오탐)."""
    m = re.search(r"\b(revenues?|sales|operating income|operating margin|gross margin|margins?|net interest income)\b",
                  quote, re.I)
    head = quote[max(0, m.start() - 40): m.start()] if m else ""
    c = _SEG_CUE.search(head)
    return c.group(1).lower() if c else None


def _segment_of_old(quote: str) -> str | None:
    """'Intelligent Cloud revenue', 'In Azure, we expect revenue growth', 'M365 commercial cloud revenue' -> segment."""
    m = re.search(r"\b(revenues?|sales|operating income|operating margin|gross margin|margins?|net interest income)\b",
                  quote, re.I)
    head = quote[max(0, m.start() - 40): m.start()] if m else ""
    head = head.split(",")[-1]
    if not head.strip():
        return None
    if re.search(r"\bsegment\b|\bbusiness unit\b|\bdivision\b", head, re.I):
        return "segment"
    toks = re.findall(r"[A-Za-z][A-Za-z0-9&+\-]*(?:'s|’s)?", head)
    names = []
    has_verb = re.search(r"\b(expect|anticipat|forecast|guid|project|see|believe|is|are|will|should|remain)", head, re.I)
    for i, w in enumerate(toks):
        if (i == 0 and has_verb and not any(ch.isdigit() for ch in w)) or w.endswith(("'s", "’s")) or _ALLOWED_CAPS.match(w) or w in _NOT_SEGMENT:
            continue  # sentence start, possessive company name ("NVIDIA's revenue"), periods and filler
        if w[0].isupper() or any(ch.isdigit() for ch in w):
            names.append(w)
    return " ".join(names[:3]) if names else None


def _item_id(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:12]


# ---------------------------------------------------------------------------------------
# rule engine
# ---------------------------------------------------------------------------------------
def extract_rules(text: str, default_tf: dict | None = None) -> list[dict]:
    items: list[dict] = []
    ctx_tf = default_tf
    since_heading = 0
    for start, end, s in sentences(text):
        tf = timeframe(s)
        since_heading += 1
        if since_heading > 12 and ctx_tf is not default_tf:  # a heading's period only covers the lines under it
            ctx_tf = default_tf
        if tf and not re.search(r"\d+(\.\d+)?\s*(%|percent|billion|million)|\$\d", s):
            if _fwd(s) and len(s) < 160:  # e.g. "Outlook for the third quarter of fiscal 2025"
                ctx_tf = {**tf, "from_heading": True}
                since_heading = 0
            continue
        if not _fwd(s) and not (ctx_tf and ctx_tf.get("from_heading")):
            continue
        if not _fwd(s) and not re.search(r"\d\s*%?\s*(?:to|-|–)\s*\$?\d", s):
            continue                            # 제목 아래라도 범위가 없는 숫자 나열은 기준값·실적이다
        if len(s) > 700:
            continue                            # 표가 한 줄로 이어진 긴 덩어리
        if _PAST_ONLY.search(s) and not _fwd(s):
            continue
        if _SKIP.search(s):
            continue
        if _table_row(s):  # financial-statement rows, not guidance
            continue
        quote_s = s
        s = _COMPARED.split(s)[0]               # "versus fiscal 2025 EPS of $6.51" 같은 기준값은 보지 않는다
        mentions = [m for m in metric_mentions(s) if not METRICS[m[2]].get("helper")]
        if not mentions:
            continue
        use_tf = tf or ctx_tf
        if tf and tf.get("period_type") != "H":  # spoken guidance: the period carries to the next sentences
            ctx_tf = {**tf, "from_heading": bool(ctx_tf and ctx_tf.get("from_heading"))}
        if re.search(r"gaap and non-gaap", s, re.I) and not re.search(r"respectively", s, re.I) and mentions:
            key = mentions[0][2]
            pv = parse_values(s[mentions[0][1]:], key, s)
            if pv:
                for b in ("GAAP", "non-GAAP"):
                    items.append(_mk(key, b, dict(pv), use_tf, quote_s, start, end, "rule"))
                continue
        # "GAAP and non-GAAP X are expected to be A and B, respectively"
        if re.search(r"respectively", s, re.I) and re.search(r"gaap and non-gaap", s, re.I) and len(mentions) >= 1:
            key = mentions[0][2]
            seg = s[mentions[0][1]:]
            toks = [t for t in _tokens(seg) if not t["bps"]]
            want = "pct" if METRICS[key]["kind"] == "ratio" else "usd"
            vals = [t for t in toks if t["typ"] == want][:2]
            pm = _PM.search(seg)
            for b, t in zip(("GAAP", "non-GAAP"), vals):
                pv = _point(t["v"], pm, key, want)
                if pv:
                    items.append(_mk(key, b, pv, use_tf, quote_s, start, end, "rule"))
            continue
        for i, (ms, me, key) in enumerate(mentions):
            nxt = mentions[i + 1][0] if i + 1 < len(mentions) else len(s)
            seg = s[ms:nxt]
            pv = parse_values(seg, key, s)
            if pv is None and i == 0:
                pv = parse_values(s[:ms], key, s)  # "74.5% gross margin"
            if pv:
                prev_end = mentions[i - 1][1] if i else 0
                b = basis(s[max(prev_end, ms - 40):me])
                if b == "unspecified" and re.search(r"(gaap|adjusted) basis", seg, re.I):
                    b = basis(seg)
                if b == "unspecified" and len(mentions) == 1:
                    b = basis(s)
                items.append(_mk(key, b, pv, use_tf, quote_s, start, end, "rule"))
    return dedupe(items)


def _point(v: float, pm, key: str, want: str) -> dict | None:
    kind_m = METRICS[key]["kind"]
    low = high = v
    if pm:
        tol, u = float(pm.group(1)), pm.group(2).lower()
        if u.startswith(("basis", "bps")):
            low, high = v - tol / 100, v + tol / 100
        elif want == "pct":
            low, high = v - tol, v + tol
        else:
            low, high = v * (1 - tol / 100), v * (1 + tol / 100)
    if want == "usd" and kind_m == "amount" and v < 1e5:
        return None
    unit = "%" if want == "pct" else ("USD/share" if kind_m == "per_share" else "USD")
    kind = "ratio" if kind_m == "ratio" else "level"
    return {"kind": kind, "low": round(low, 6), "high": round(high, 6), "mid": round(v, 6), "unit": unit,
            "pm": bool(pm)}


def _mk(key, b, pv, tf, quote, start, end, how) -> dict:
    tf = dict(tf or {"period_type": "Q", "relative": "current", "text": "", "assumed": True})
    tf.pop("from_heading", None)
    return {
        "metric": key, "metric_label": label(key), "basis": b, **pv,
        "period_type": tf.get("period_type", "Q"), "quarter": tf.get("quarter"),
        "fiscal_year": tf.get("fiscal_year"), "relative": tf.get("relative"),
        "timeframe_text": tf.get("text", ""), "timeframe_assumed": bool(tf.get("assumed")),
        "quote": quote, "span": [start, end], "extractor": how,
    }


def dedupe(items: list[dict]) -> list[dict]:
    out: list[dict] = []
    for it in items:
        dup = next((o for o in out if o["metric"] == it["metric"] and o["basis"] == it["basis"]
                    and o["kind"] == it["kind"] and o["period_type"] == it["period_type"]
                    and o.get("quarter") == it.get("quarter")
                    and abs(o["mid"] - it["mid"]) <= 0.005 * max(abs(o["mid"]), 1e-9)), None)
        if dup is None:
            out.append(it)
        elif it["extractor"] != dup["extractor"]:
            dup["extractor"] = "rule+llm"
    return out
