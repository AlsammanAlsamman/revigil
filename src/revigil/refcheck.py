"""Check every reference of a manuscript against Crossref.

For each entry: does the work exist, do the year / first author / journal agree, is it retracted,
and where is it cited in the text (so you can judge whether it supports the sentence).
Statuses: ok, mismatch (found but details differ), not_found, retracted, concern (expression of
concern), no_lookup (lookup failed).
"""
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from .lookup import get_json

DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)", re.I)
YEAR = re.compile(r"\b(19[5-9]\d|20[0-4]\d)[a-z]?\b")
HEAD = re.compile(r"^\s*(references|literature cited|bibliography|works cited|reference list)\s*$", re.I | re.M)
STOP = re.compile(r"^\s*(supplementary|supporting information|figure legends|figure captions|tables?\s*$|appendix)",
                  re.I | re.M)


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9 ]", " ", s.lower())


def split_references(text: str) -> tuple[list, str]:
    """Return (entries, body text before the reference list)."""
    heads = list(HEAD.finditer(text))
    if not heads:
        return [], text
    h = heads[-1]
    body, rest = text[:h.start()], text[h.end():]
    stop = STOP.search(rest)
    if stop and stop.start() > 500:
        rest = rest[:stop.start()]
    lines = [l.rstrip() for l in rest.splitlines()]
    # manuscripts with line numbers: strip a trailing line number when most lines carry one
    nonempty = [l for l in lines if l.strip()]
    tail = re.compile(r"\s+\d{1,5}$")
    if nonempty and sum(bool(tail.search(l)) for l in nonempty) > 0.5 * len(nonempty):
        lines = [tail.sub("", l) for l in lines]
    numbered = sum(bool(re.match(r"^\s*(\[\d{1,3}\]|\d{1,3}[.)])\s+\S", l)) for l in lines)
    entries, cur = [], ""
    for l in lines:
        if not l.strip():
            continue
        if numbered >= 5:
            start = re.match(r"^\s*(\[\d{1,3}\]|\d{1,3}[.)])\s+\S", l)
        else:
            start = re.match(r"^\s*[A-Z][A-Za-z'’\-]+(?: [A-Z][a-z]+)?,?\s+(?:[A-Z]\.|[A-Z]{1,3}\b|[A-Z][a-z]+,)", l) \
                and (not cur or re.search(r"[.)]\s*$|\d\s*$|\b10\.\d{4}", cur))
        if start and cur:
            entries.append(cur.strip())
            cur = l.strip()
        else:
            cur = (cur + " " + l.strip()) if cur else l.strip()
    if cur:
        entries.append(cur.strip())
    entries = [re.sub(r"-\s+(?=[a-z])", "", e) for e in entries if len(e) > 25]
    return entries, body


def _first_author(entry: str) -> str:
    e = re.sub(r"^\s*(\[\d+\]|\d+[.)])\s*", "", entry)
    m = re.match(r"([A-Z][A-Za-z'’\-]+(?: [a-z]{1,3} [A-Z][A-Za-z\-]+)?)", e)
    return m.group(1) if m else ""


def _cited_numbers(s: str) -> set:
    """'[1, 3-5]' -> {1, 3, 4, 5}."""
    out = set()
    for a, b in re.findall(r"(\d+)\s*(?:[–-]\s*(\d+))?", s):
        lo, hi = int(a), int(b or a)
        if 0 < lo <= hi and hi - lo < 50:
            out.update(range(lo, hi + 1))
    return out


def _contexts(body: str, entry: str, index: int, numbered: bool) -> list:
    out = []
    if numbered:
        n = index + 1
        # [3], [1,3], [2-5], (3) and superscript-style "text.3" / "text,3" written without a space.
        # A bare number after a space ("in 2 groups") is not a citation. Ranges are expanded below.
        pat = re.compile(rf"\[[\d,\s–-]*\]|\([\d,\s–-]*\)|(?<=[a-z][.,])\d+(?:[,–-]\d+)*(?=[\s.,;]|$)")
    else:
        au, yr = _first_author(entry), (YEAR.search(entry) or [None])[0] if YEAR.search(entry) else None
        if not au or not yr:
            return out
        pat = re.compile(rf"{re.escape(au)}[^()]{{0,40}}?\(?{yr}|{re.escape(au)} et al\.?,? \(?{yr}")
    for m in pat.finditer(body):
        if numbered and n not in _cited_numbers(m.group(0)):
            continue
        s = body.rfind(".", 0, m.start()) + 1
        e = body.find(".", m.end())
        out.append(re.sub(r"\s+", " ", body[s:e + 1 if e > 0 else m.end() + 200]).strip()[:400])
        if len(out) >= 3:
            break
    return out


def check_entry(entry: str) -> dict:
    res = {"entry": entry[:500], "status": "no_lookup"}
    year = YEAR.findall(entry)
    res["year"] = int(year[0][:4]) if year else None
    doi = DOI.search(entry)
    item = None
    try:
        if doi:
            d = doi.group(1).rstrip(".,;)")
            j = get_json("https://api.crossref.org/works/" + quote(d, safe="/()<>;:._-"))
            item = (j or {}).get("message")
            res["doi"] = d
        if not item:
            q = re.sub(r"https?://\S+|\bdoi:?\S*", "", entry)[:400]
            j = get_json("https://api.crossref.org/works", {"query.bibliographic": q, "rows": 3,
                         "select": "DOI,title,author,issued,container-title,type,update-to,relation"})
            best, score = None, 0
            ne = _norm(entry)
            for it in (j or {}).get("message", {}).get("items", []):
                t = _norm((it.get("title") or [""])[0])
                words = [w for w in t.split() if len(w) > 3]
                if not words:
                    continue
                sc = sum(w in ne for w in words) / len(words)
                if sc > score:
                    best, score = it, sc
            if best and score >= 0.7:
                item = best
            res["title_match"] = round(score, 2)
    except Exception as e:
        res["error"] = str(e)[:200]
        return res
    if not item:
        res["status"] = "not_found"
        return res
    res["doi"] = item.get("DOI", res.get("doi"))
    res["found_title"] = (item.get("title") or [""])[0][:300]
    res["found_journal"] = (item.get("container-title") or [""])[0][:200]
    parts = (item.get("issued") or {}).get("date-parts") or [[None]]
    res["found_year"] = parts[0][0]
    fam = [a.get("family", "") for a in item.get("author", [])[:1]]
    res["found_first_author"] = fam[0] if fam else ""
    issues = []
    if res["year"] and res["found_year"] and abs(res["year"] - res["found_year"]) > 1:
        issues.append(f"year {res['year']} vs {res['found_year']}")
    if res["found_first_author"] and _norm(res["found_first_author"]).strip() not in _norm(entry[:200]):
        issues.append(f"first author should be {res['found_first_author']}")
    if res.get("title_match") is None and res["found_title"]:  # DOI given: does the title fit the DOI?
        words = [w for w in _norm(res["found_title"]).split() if len(w) > 3]
        sc = sum(w in _norm(entry) for w in words) / len(words) if words else 1
        if sc < 0.6:
            issues.append("DOI points to a different paper")
    # retraction: Crossref lists retraction/withdrawal notices that update this DOI
    try:
        n = get_json("https://api.crossref.org/works", {"filter": f"updates:{res['doi']}", "rows": 5,
                     "select": "DOI,type,update-to"})
        for it in (n or {}).get("message", {}).get("items", []):
            for u in it.get("update-to", []):
                if u.get("DOI", "").lower() == res["doi"].lower() and u.get("type") in ("retraction", "withdrawal",
                                                                                        "expression_of_concern"):
                    if res.get("retraction") not in ("retraction", "withdrawal"):  # strongest notice wins
                        res["retraction"] = u.get("type")
    except Exception:
        pass
    res["issues"] = issues
    if res.get("retraction") in ("retraction", "withdrawal"):
        res["status"] = "retracted"
    elif res.get("retraction") == "expression_of_concern":
        res["status"] = "concern"
    else:
        res["status"] = "mismatch" if issues else "ok"
    return res


def run(round_dir: Path, text_file: Path | None = None, limit: int = 250, progress=None) -> dict:
    prepared = round_dir / "prepared"
    files = [text_file] if text_file else sorted(prepared.glob("*.txt"), key=lambda p: -p.stat().st_size)[:1]
    text = files[0].read_text(encoding="utf-8", errors="replace") if files else ""
    entries, body = split_references(text)
    numbered = bool(entries) and sum(bool(re.match(r"^\s*(\[\d+\]|\d+[.)])", e)) for e in entries) > len(entries) / 2
    out = []
    for i, e in enumerate(entries[:limit]):
        r = check_entry(e)
        r["cited_in"] = _contexts(body, e, i, numbered)
        r["n"] = i + 1
        out.append(r)
        if progress:
            progress(i + 1, len(entries[:limit]))
    this_year = datetime.now().year
    years = [r["year"] for r in out if r.get("year")]
    summary = {k: sum(r["status"] == k for r in out) for k in ("ok", "mismatch", "not_found", "retracted", "concern", "no_lookup")}
    summary.update({
        "references": len(entries), "checked": len(out), "uncited": sum(not r["cited_in"] for r in out),
        "recent_5y_pct": round(100 * sum(y >= this_year - 5 for y in years) / len(years)) if years else None,
        "median_year": sorted(years)[len(years) // 2] if years else None,
        "future_dated": sum(y > this_year for y in years),
    })
    res = {"generated": datetime.now().isoformat(timespec="seconds"), "file": files[0].name if files else None,
           "numbered": numbered, "summary": summary, "references": out}
    d = round_dir / "checks"
    d.mkdir(exist_ok=True)
    (d / "references.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    return res
