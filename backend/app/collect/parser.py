"""문서 파서 (A): 공시 HTML → 텍스트, 문서 종류, 가이던스 등급, 구간 위치.

html_to_text()  표 셀을 ' | '로 잇고 값 셀을 항목명 줄에 붙인다 ("Revenue | $18.95B – $19.60B").
doc_role()      press_release / cfo_commentary / presentation / shareholder_letter / other
detect()        문서의 가이던스 등급 (S&P 500 전수 조사와 같은 규칙)
                A = Outlook/Guidance 제목 아래 숫자 가이던스, B = 제목 없이 문장·표, N = 없음
sections()      문서 전체를 겹치지 않게 덮는 (시작, 끝, 구간) 목록 → document_section
                outlook(가이던스), quote(경영진 발언), other(면책·회사 소개·연락처), results(나머지)
"""
from __future__ import annotations

import html as _html
import re
from dataclasses import dataclass

_SGML_HEAD = re.compile(r"(?is)^\s*<DOCUMENT>.*?<TEXT>")
_SGML_TAIL = re.compile(r"(?is)</TEXT>\s*</DOCUMENT>\s*$")
_TYPE = re.compile(r"(?i)<TYPE>\s*([^\s<]+)")


def exhibit_type(raw: str) -> str:
    """EX-99.1, EX-99.2 ... from the SGML wrapper SEC adds to archived documents ('' if absent)."""
    m = _TYPE.search(raw[:500])
    return m.group(1).upper() if m else ""


def html_to_text(raw: str) -> str:
    raw = _SGML_TAIL.sub("", _SGML_HEAD.sub("", raw))
    raw = re.sub(r"(?is)<ix:header>.*?</ix:header>", " ", raw)          # hidden inline-XBRL facts
    raw = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d|table)>", "\n", raw)
    raw = re.sub(r"(?i)</t[dh]>", " | ", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    raw = _html.unescape(raw).replace("\xa0", " ").replace("​", "")
    out: list[str] = []
    for line in raw.split("\n"):
        line = re.sub(r"[ \t\r\f\v]+", " ", line).strip()
        if not line or re.fullmatch(r"[|\s]+", line):
            continue
        if line.startswith("|") and out:      # value cells of a table row -> append to the label line
            out[-1] += " " + line
        else:
            out.append(line)
    return "\n".join(out)


_ROLE_BY_NAME = [
    ("cfo_commentary", re.compile(r"(?i)cfo|commentary")),
    ("shareholder_letter", re.compile(r"(?i)letter")),
    ("presentation", re.compile(r"(?i)presentation|slides?|deck")),
    ("press_release", re.compile(r"(?i)ex-?99[-_.]?0?1\b|ex991|exhibit-?99-?1|press|release|earnings|results")),
]


def doc_role(name: str, ex_type: str, text: str = "") -> str:
    for role, rx in _ROLE_BY_NAME:
        if rx.search(name):
            return role
    head = text[:1500].lower()
    if "cfo commentary" in head or "commentary on" in head:
        return "cfo_commentary"
    if ex_type in ("EX-99.1", "EX-99"):
        return "press_release"
    return "other"


# ================================================================ 가이던스 등급과 구간



HEADING = re.compile(r"(?i)^\W*[\w\s&,'’-]{0,40}\b(outlook|guidance|targets?|expectations|forecast)\b[\w\s:()&,'’-]{0,40}$")
FOOTNOTE_HEAD = re.compile(r"(?i)^\s*([*†‡]|\(\d+\)|\d\s)|previous|prior|provided in|reconciliation")
FUTURE = re.compile(r"(?i)\b(expect\w*|anticipat\w*|project\w*|guidance|outlook|targets?|forecast\w*|reaffirm\w*|"
                    r"rais(e|es|ed|ing)|now sees|assum\w*|plans? to|will be)\b")
RANGE = re.compile(r"(?i)(\d[\d.,]*\s*(%|billion|million|b|m)?\s*(to|-|–|through)\s*\$?\s?\d)|plus or minus|±|"
                   r"approximately|at least|at most|up to|between|~\s?\d")
PAST = re.compile(r"(?i)\b(was|were|generated|increased|decreased|grew|reported|delivered|pleased|achieved)\b")
NUM = re.compile(r"(\$\s?\d[\d,.]*\s?(billion|million|thousand|b|m)?\b|\d+(\.\d+)?\s?%|\d+(\.\d+)?\s?(billion|million)\b)", re.I)
VERB = re.compile(r"(?i)\b(expects?|expected|anticipates?|guidance|outlook|forecasts?|projects?|targets?|"
                  r"reaffirm(s|ed)?|rais(es|ed)|lower(s|ed)|narrow(s|ed)|updat(es|ed))\b")
PERIOD = re.compile(r"(?i)\b(quarter|fiscal|full[- ]year|year|20\d\d|FY\s?\d{2,4})\b")
BOILER = re.compile(r"(?i)forward[- ]looking|safe harbor|could differ|risks? and uncertaint|no obligation|"
                    r"not undertake|reconciliation")
METRICS = {
    "revenue": r"\b(revenues?|net sales|sales)\b",
    "eps": r"\b(eps|earnings per (diluted )?share|per (diluted )?share)\b",
    "operating_income": r"\b(operating (income|profit|margin)|ebit)\b",
    "gross_margin": r"\bgross margins?\b",
    "capex": r"\b(capital expenditures?|capex|purchases of property and equipment)\b",
    "fcf": r"\bfree cash flow\b",
    "ebitda": r"\bebitda\b",
    "net_income": r"\bnet income\b",
    "nii": r"\bnet interest income\b",
    "opex": r"\boperating expenses\b",
}
METRIC_RE = {k: re.compile(v, re.I) for k, v in METRICS.items()}

# a heading that ends the outlook block
STOP = re.compile(r"(?i)^\W*(conference call|webcast|earnings call|non-gaap|use of non-gaap|about [A-Z]|"
                  r"forward[- ]looking statements?|cautionary|safe harbor|reconciliation|contacts?\b|media contact|"
                  r"investor (relations|contact)|recent highlights|(business |financial |quarterly )?highlights|"
                  r"(condensed )?consolidated|segment (results|information|highlights)|summary of|additional information)")
BOILER_HEAD = re.compile(r"(?i)^\W*(forward[- ]looking statements?|cautionary|safe harbor|about [A-Z]|contacts?\b|"
                         r"media contact|investor (relations|contact)|non-gaap financial (measures|information)|"
                         r"use of non-gaap)")
QUOTE = re.compile(r"[“\"][^”\"]{40,}")
SAID = re.compile(r"(?i)\b(said|says|commented|stated|added|noted)\b")
OUTLOOK_MAX = 5000
# press-release headline/sub-headline ("Updates Fiscal 2026 Guidance") is not a section heading
HEADLINE = re.compile(r"(?i)^\W*(updates?|raises?|maintains?|reaffirms?|lowers?|narrows?|provides?|reports?|"
                      r"announces?|delivers?|increases?|issues?|initiates?|reiterates?|confirms?)\b")


def _generic_heading(line: str) -> bool:
    """Short title-like line (ends a block). Table rows, bullets and sentences are not headings."""
    s = line.strip()
    if not s or len(s) > 60 or "|" in s or s[0] in "•·-–*(" or s[-1] in ".,;:" or not s[0].isupper():
        return False
    words = re.findall(r"[A-Za-z][\w'’&-]*", s)
    if not words or len(words) > 8 or sum(ch.isdigit() for ch in s) > 4:
        return False
    small = {"and", "of", "the", "for", "to", "in", "on", "a", "an", "by", "with", "&"}
    caps = sum(1 for w in words if w[0].isupper() or w.lower() in small)
    return caps / len(words) >= 0.8
SPLIT = re.compile(r"(?<=[.;])\s+|\n")


def metrics_in(text: str) -> list[str]:
    return sorted(k for k, r in METRIC_RE.items() if r.search(text))


def guidance_like(s: str) -> bool:
    """A sentence that reads as a forward-looking number for a known metric."""
    if not (NUM.search(s) and metrics_in(s)) or BOILER.search(s):
        return False
    if FUTURE.search(s):
        return True
    if PAST.search(s):
        return False
    return bool(RANGE.search(s) or "|" in s)


def _sentence_hit(s: str) -> bool:
    return len(s) <= 600 and bool(VERB.search(s) and PERIOD.search(s) and FUTURE.search(s)) and guidance_like(s)


@dataclass
class Detection:
    grade: str                 # A / B / N
    metrics: list[str]
    evidence: str


def _lines(text: str) -> list[tuple[int, int, str]]:
    out, pos = [], 0
    for line in text.split("\n"):
        out.append((pos, pos + len(line), line))
        pos += len(line) + 1
    return out


def _is_outlook_heading(line: str) -> bool:
    s = line.strip(" |")
    return (len(s) <= 90 and bool(HEADING.match(s)) and not BOILER.search(s) and not FOOTNOTE_HEAD.search(s)
            and not HEADLINE.match(s))


def _outlook_blocks(text: str) -> list[tuple[int, int]]:
    """(start, end) of each heading-led outlook block whose body holds a forward-looking number."""
    lines = _lines(text)
    blocks: list[tuple[int, int]] = []
    i = 0
    while i < len(lines):
        start, _, line = lines[i]
        if not _is_outlook_heading(line):
            i += 1
            continue
        window = "\n".join(l for _, _, l in lines[i + 1:i + 40])[:2500]
        if not any(guidance_like(x) for x in SPLIT.split(window)):
            i += 1
            continue
        j = i + 1
        while j < len(lines):
            s, _, l = lines[j]
            if s - start > OUTLOOK_MAX:
                break
            ls = l.strip(" |")
            if len(ls) <= 80 and STOP.match(ls):
                break
            if j > i + 1 and _generic_heading(ls) and not _is_outlook_heading(ls):
                break
            j += 1
        end = lines[j - 1][1]
        blocks.append((start, end))
        i = j
    return blocks


def detect(text: str) -> Detection:
    for s, e in _outlook_blocks(text):
        head, _, body = text[s:e].partition("\n")
        hits = [x for x in SPLIT.split(body[:2500]) if guidance_like(x)]
        if hits:
            ms = sorted({m for x in hits for m in metrics_in(x)})
            return Detection("A", ms, (head.strip() + " :: " + hits[0])[:400])
    hits = [x for x in SPLIT.split(text) if _sentence_hit(x)]
    if hits:
        return Detection("B", sorted({m for x in hits for m in metrics_in(x)}), hits[0][:400])
    found, ev = set(), ""
    for _, _, frag in _table_windows(text):
        for k, r in METRIC_RE.items():
            if r.search(frag):
                found.add(k)
        ev = ev or frag[:400].replace("\n", " ")
    if found:
        return Detection("B", sorted(found), ev)
    return Detection("N", [], "")


def _table_windows(text: str):
    """Guidance tables without line breaks: 'guidance' then, within 900 chars, metric + number + range."""
    for m in re.finditer(r"(?i)\b(guidance|outlook|targets?)\b", text):
        if BOILER.search(text[max(0, m.start() - 150):m.end() + 60]):
            continue
        win = text[m.start():m.start() + 900]
        for r in METRIC_RE.values():
            for mm in r.finditer(win):
                frag = win[mm.start():mm.end() + 120]
                if NUM.search(frag) and RANGE.search(frag) and not BOILER.search(frag):
                    yield m.start(), m.start() + len(win), win
                    break
            else:
                continue
            break


def sections(text: str) -> list[tuple[int, int, str]]:
    """Label every line, then merge runs into spans covering [0, len(text))."""
    lines = _lines(text)
    label = ["results"] * len(lines)

    # 1) boilerplate blocks: from a boilerplate heading to the next heading-like short line
    in_boiler = False
    for k, (_, _, l) in enumerate(lines):
        s = l.strip(" |")
        if len(s) <= 80 and BOILER_HEAD.match(s):
            in_boiler = True
        elif in_boiler and len(s) <= 80 and (STOP.match(s) or _is_outlook_heading(s)) and not BOILER_HEAD.match(s):
            in_boiler = False
        if in_boiler:
            label[k] = "other"

    # 2) quotes from executives
    for k, (_, _, l) in enumerate(lines):
        if QUOTE.search(l) and SAID.search(l):
            label[k] = "quote"

    # 3) outlook: heading-led blocks, else forward-looking sentences, else guidance tables
    blocks = _outlook_blocks(text)
    if not blocks:
        blocks = [(s, e) for s, e, l in lines if any(_sentence_hit(x) for x in SPLIT.split(l))]
    if not blocks:
        blocks = [(s, e) for s, e, _ in _table_windows(text)]
    for bs, be in blocks:
        for k, (s, e, _) in enumerate(lines):
            if s < be and e > bs:
                label[k] = "outlook"

    spans: list[list] = []
    for k, (s, e, _) in enumerate(lines):
        if spans and spans[-1][2] == label[k]:
            spans[-1][1] = e
        else:
            if spans:
                spans[-1][1] = s           # cover the newline between runs
            spans.append([s, e, label[k]])
    if spans:
        spans[-1][1] = len(text)
    return [tuple(x) for x in spans]


# ================================================================ 10-K / 10-Q 본문 구간
# 10-K: Item 1 Business → business, Item 7 MD&A → mdna. 10-Q: Part I Item 2 MD&A → mdna.
# 목차(TOC)에도 같은 제목이 나오므로, 같은 항목 제목이 여러 번이면 다음 항목 제목까지의
# 길이가 가장 긴 것을 본문으로 본다 (목차 항목은 몇십 자뿐이다).
_ITEM = re.compile(r"(?i)^\W*(?:part\s+i{1,2}\W+)?item\s*(\d{1,2}[a-c]?)(?=[\s.:\-–—|]|$)[\s.:\-–—|]*(.*)$")
_PART = re.compile(r"(?i)^\W*part\s+(i{1,2})\b")
_MIN_BODY = 2000


def _item_headings(text: str) -> list[tuple[int, str, str, str]]:
    """(위치, 항목 번호, 제목 소문자, 파트) — 제목이 다음 줄에 있으면 붙여 읽는다."""
    lines = _lines(text)
    out, part = [], ""
    for k, (s, _, line) in enumerate(lines):
        stripped = line.strip(" |")
        pm = _PART.match(stripped)
        if pm and len(stripped) <= 120:
            part = pm.group(1).upper()
        m = _ITEM.match(stripped)
        if not m or len(stripped) > 200:
            continue
        title = re.sub(r"[|\d\s]+$", "", m.group(2)).strip(" |.")
        if len(title) < 4 and k + 1 < len(lines):
            title = lines[k + 1][2].strip(" |")[:200]
        out.append((s, m.group(1).upper(), title.lower(), part))
    return out


def _best_span(heads: list[tuple[int, str, str, str]], want, end_of_text: int) -> tuple[int, int] | None:
    best = None
    for i, (pos, key, title, part) in enumerate(heads):
        if not want(key, title, part):
            continue
        nxt = next((h[0] for h in heads[i + 1:] if h[1] != key), end_of_text)
        if nxt - pos >= _MIN_BODY and (best is None or nxt - pos > best[1] - best[0]):
            best = (pos, nxt)
    return best


def _is_mdna(title: str) -> bool:
    return "management" in title and "discussion" in title


def periodic_sections(text: str, form: str) -> list[tuple[int, int, str]]:
    """10-K/10-Q 본문을 business·mdna·other 구간으로 나눈다. 문서 전체를 겹치지 않게 덮는다."""
    heads = _item_headings(text)
    found: list[tuple[int, int, str]] = []
    if form.startswith("10-K"):
        b = _best_span(heads, lambda k, t, p: k == "1" and "business" in t, len(text))
        m = _best_span(heads, lambda k, t, p: k == "7" and _is_mdna(t), len(text))
        found += [(*b, "business")] if b else []
        found += [(*m, "mdna")] if m else []
    elif form.startswith("10-Q"):
        m = _best_span(heads, lambda k, t, p: k == "2" and _is_mdna(t) and p != "II", len(text))
        found += [(*m, "mdna")] if m else []
    found.sort()
    spans, pos = [], 0
    for s, e, lab in found:
        if s < pos:
            continue
        if s > pos:
            spans.append((pos, s, "other"))
        spans.append((s, e, lab))
        pos = e
    if pos < len(text):
        spans.append((pos, len(text), "other"))
    return spans
