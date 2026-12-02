"""Background check of a manuscript's authors with OpenAlex (public, free).

Per author: best-matching OpenAlex profile (with how many other people share the name), works,
citations, h-index, institution, ORCID, main topics, and retracted papers.
For the manuscript: how many references include one of the authors (self-citation share), and,
if you set your own OpenAlex ID in Settings, co-authored papers with you (conflict of interest).
Name matches can be wrong for common names: the "candidates" count says how sure the match is.
"""
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from .config import load_settings
from .lookup import get_json
from .refcheck import split_references

OA = "https://api.openalex.org"


def _ascii(s):
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def _surname(name: str) -> str:
    parts = [p for p in re.split(r"\s+", name.strip()) if p]
    return parts[-1] if parts else ""


def lookup_author(name: str, my_id: str | None = None) -> dict:
    j = get_json(f"{OA}/authors", {"search": name, "per-page": 10})
    results = (j or {}).get("results", [])
    # same surname and same first initial; OpenAlex splits one person into several profiles,
    # so take the largest and report how many look-alikes there are
    key = lambda s: (_ascii(_surname(s)).lower(), _ascii(s.strip()[:1]).lower())
    same = [r for r in results if key(r.get("display_name", "")) == key(name)] or results[:1]
    if not same:
        return {"name": name, "found": False}
    best = max(same, key=lambda r: r.get("works_count", 0))
    aid = best["id"].rsplit("/", 1)[-1]
    inst = (best.get("last_known_institutions") or [{}])
    out = {
        "name": name, "found": True, "openalex": best["id"], "display_name": best.get("display_name"),
        "candidates": len(same), "orcid": best.get("orcid"),
        "works": best.get("works_count"), "citations": best.get("cited_by_count"),
        "h_index": (best.get("summary_stats") or {}).get("h_index"),
        "i10_index": (best.get("summary_stats") or {}).get("i10_index"),
        "institution": inst[0].get("display_name") if inst else None,
        "country": inst[0].get("country_code") if inst else None,
        "topics": [t.get("display_name") for t in (best.get("topics") or [])[:4]],
    }
    try:
        r = get_json(f"{OA}/works", {"filter": f"author.id:{aid},is_retracted:true", "per-page": 5,
                                     "select": "id,display_name,publication_year,doi"})
        out["retracted"] = (r or {}).get("meta", {}).get("count", 0)
        out["retracted_works"] = [{"title": w.get("display_name"), "year": w.get("publication_year"),
                                   "doi": w.get("doi")} for w in (r or {}).get("results", [])]
    except Exception:
        out["retracted"] = None
    try:
        y = get_json(f"{OA}/works", {"filter": f"author.id:{aid},publication_year:{datetime.now().year - 1}",
                                     "per-page": 1, "select": "id"})
        out["works_last_year"] = (y or {}).get("meta", {}).get("count")
    except Exception:
        pass
    if my_id:
        try:
            c = get_json(f"{OA}/works", {"filter": f"author.id:{aid},author.id:{my_id}", "per-page": 3,
                                         "select": "id,display_name,publication_year"})
            out["coauthored_with_me"] = (c or {}).get("meta", {}).get("count", 0)
        except Exception:
            pass
    return out


def run(article: dict, round_dir: Path, text_file: Path | None = None, max_authors: int = 30) -> dict:
    settings = load_settings()
    my_id = (settings.get("my_openalex_id") or "").strip().rsplit("/", 1)[-1] or None
    names = [n for n in article.get("authors", []) if n and len(n) > 3][:max_authors]
    authors = []
    for n in names:
        try:
            authors.append(lookup_author(n, my_id))
        except Exception as e:
            authors.append({"name": n, "found": False, "error": str(e)[:200]})
    prepared = round_dir / "prepared"
    files = [text_file] if text_file else sorted(prepared.glob("*.txt"), key=lambda p: -p.stat().st_size)[:1]
    refs = []
    if files:
        refs, _ = split_references(files[0].read_text(encoding="utf-8", errors="replace"))
    surnames = {_ascii(_surname(n)) for n in names if len(_surname(n)) > 2}
    self_refs = [r[:200] for r in refs if any(re.search(rf"\b{re.escape(s)}\b", _ascii(r[:300])) for s in surnames)]
    summary = {
        "authors": len(names), "found": sum(a.get("found", False) for a in authors),
        "with_retractions": sum(1 for a in authors if a.get("retracted")),
        "ambiguous": sum(1 for a in authors if a.get("candidates", 1) > 1),
        "self_citations": len(self_refs), "references": len(refs),
        "self_citation_pct": round(100 * len(self_refs) / len(refs)) if refs else None,
        "coi": sum(1 for a in authors if a.get("coauthored_with_me")),
        "note": "" if names else "article.json has no author names: add them to run this check",
    }
    res = {"generated": datetime.now().isoformat(timespec="seconds"), "summary": summary, "authors": authors,
           "self_citing_references": self_refs[:60]}
    d = round_dir / "checks"
    d.mkdir(exist_ok=True)
    (d / "authors.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    return res
