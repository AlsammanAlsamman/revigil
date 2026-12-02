"""Read the articles/ folder and the skill files into dashboard numbers."""
import json
import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from .config import ARTICLES, SKILLS

TITLES = ("Writing", "Results", "Discussion")
POINT = re.compile(r"^\s*(\d+)\.\s+(.*\S)")
STATUS_WORDS = [("not done", "not_done"), ("not as promised", "not_done"), ("partly", "partly"),
                ("done", "done"), ("n/a", "na")]


def _dated(v) -> bool:
    """A real YYYY-MM-DD date (the article template's "YYYY-MM-DD" placeholder is not)."""
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v or "")))


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def parse_review(text: str) -> dict:
    sections, cur, intro = {t: [] for t in TITLES}, None, []
    for line in text.splitlines():
        s = line.strip()
        if s in TITLES:
            cur = s
            continue
        m = POINT.match(line)
        if m and cur:
            sections[cur].append(m.group(2))
        elif s and cur is None:
            intro.append(s)
    pts = [p for t in TITLES for p in sections[t]]
    verdict = "unknown"
    low = " ".join(intro).lower()
    if "not find the manuscript suitable" in low or "not suitable for publication" in low:
        verdict = "reject"
    elif "number of weaknesses" in low:
        verdict = "major revision"
    elif "could benefit from some adjustments" in low:
        verdict = "minor revision"
    return {
        "counts": {t: len(sections[t]) for t in TITLES},
        "total": len(pts),
        "mean_words": round(sum(len(p.split()) for p in pts) / len(pts), 1) if pts else 0,
        "verdict_from_text": verdict,
        "points": sections,
    }


def parse_compliance(text: str) -> dict:
    """Count Done / Partly / Not done rows of a markdown compliance table."""
    c = Counter()
    for line in text.splitlines():
        if not line.startswith("|") or "---" in line:
            continue
        cells = [x.strip().lower() for x in line.strip("|").split("|")]
        if len(cells) < 3 or cells[0] in ("#", ""):
            continue
        status = cells[2]
        for word, key in STATUS_WORDS:
            if status.startswith(word):
                c[key] += 1
                break
    return dict(c)


def _authors(a: dict):
    names, extra = [], 0
    for x in a.get("authors") or []:
        m = re.search(r"\((\d+)\s+authors?\)", x)
        if m:
            extra = int(m.group(1))
            continue
        if x.lower().startswith("et al"):
            continue
        names.append(re.sub(r"\s*\(.*?\)\s*", "", x).strip())
    return names, max(extra, len(names))


def load_article(folder: Path) -> dict | None:
    meta_file = folder / "article.json"
    if not meta_file.exists():
        return None
    try:
        a = json.loads(meta_file.read_text(encoding="utf-8"))
    except ValueError:
        return None
    names, n_auth = _authors(a)
    rounds = []
    for r in a.get("rounds", []):
        rdir = folder / r.get("folder", f"round-{r.get('round', 1)}")
        rv = parse_review(_read(rdir / "review.txt")) if (rdir / "review.txt").exists() else None
        comp = {}
        for name in ("compliance-and-checks.md", "compliance.md"):
            if (rdir / name).exists():
                comp = parse_compliance(_read(rdir / name))
                break
        checks = {}
        cdir = rdir / "checks"
        if cdir.exists():
            for f in cdir.glob("*.json"):
                try:
                    checks[f.stem] = json.loads(f.read_text(encoding="utf-8")).get("summary", {})
                except ValueError:
                    pass
        rounds.append({**{k: r.get(k) for k in ("round", "manuscript_version", "invite_accepted", "due_date",
                                                  "review_submitted", "recommendation", "editor_decision",
                                                  "reviewer_number", "wos_sent")},
                       "folder": rdir.name, "review": rv, "compliance": comp, "checks": checks})
    return {
        "id": a.get("id", folder.name), "title": a.get("title", ""), "journal": a.get("journal") or "",
        "manuscript_id": a.get("manuscript_id"), "field": a.get("field", ""), "status": a.get("status", ""),
        "authors": names, "n_authors": n_auth, "lessons_added": a.get("lessons_added", []),
        "current_round": a.get("current_round", 1), "rounds": rounds,
        "created": folder.name[:7] if re.match(r"\d{4}-\d{2}", folder.name) else None,
    }


def all_articles() -> list:
    if not ARTICLES.exists():
        return []
    out = []
    for d in sorted(ARTICLES.iterdir()):
        if d.is_dir() and d.name != "raw":
            a = load_article(d)
            if a:
                out.append(a)
    return out


def skill_changelog() -> list:
    """Dated changelog entries of lessons.md: how the reviewer skill improved over time."""
    text = _read(SKILLS / "peer-review" / "lessons.md")
    part = text.split("## Changelog", 1)[-1] if "## Changelog" in text else ""
    entries, cur = [], None
    for line in part.splitlines():
        m = re.match(r"^- (\d{4}-\d{2}-\d{2}):\s*(.*)", line)
        if m:
            cur = {"date": m.group(1), "text": m.group(2)}
            entries.append(cur)
        elif cur and line.strip():
            cur["text"] += " " + line.strip()
    lessons = len(re.findall(r"^\s*-\s", text.split("## Changelog", 1)[0], re.M))
    return {"entries": entries, "lesson_lines": lessons}


def overview() -> dict:
    arts = [a for a in all_articles() if a.get("status") != "declined"]   # invitations you turned down are not reviews
    rounds = [r for a in arts for r in a["rounds"]]
    reviewed = [r for r in rounds if r["review"]]
    rec = Counter((r.get("recommendation") or "pending") for r in rounds)
    journals = Counter(a["journal"] or "unknown" for a in arts)
    months = Counter((a["created"] or "unknown") for a in arts)
    sections = Counter()
    for r in reviewed:
        sections.update(r["review"]["counts"])
    today = date.today().isoformat()
    upcoming = sorted(
        [{"id": a["id"], "round": r["round"], "due": r["due_date"]} for a in arts for r in a["rounds"]
         if _dated(r.get("due_date")) and not r.get("review_submitted") and r["due_date"] >= today],
        key=lambda x: x["due"])
    overdue = [{"id": a["id"], "round": r["round"], "due": r["due_date"]} for a in arts for r in a["rounds"]
               if _dated(r.get("due_date")) and not r.get("review_submitted") and r["due_date"] < today]
    comp = Counter()
    for r in rounds:
        comp.update(r["compliance"])
    return {
        "generated": datetime.now().isoformat(timespec="seconds"),
        "kpi": {
            "articles": len(arts),
            "rounds": len(rounds),
            "reviews_written": len(reviewed),
            "reviews_submitted": sum(1 for r in rounds if r.get("review_submitted")),
            "wos_sent": sum(1 for r in rounds if r.get("wos_sent")),
            "points_raised": sum(r["review"]["total"] for r in reviewed),
            "mean_points": round(sum(r["review"]["total"] for r in reviewed) / len(reviewed), 1) if reviewed else 0,
            "authors_reviewed": sum(a["n_authors"] for a in arts),
            "journals": len([j for j in journals if j != "unknown"]),
            "lessons_from_articles": sum(len(a["lessons_added"]) for a in arts),
        },
        "recommendations": dict(rec),
        "journals": dict(journals),
        "by_month": dict(sorted(months.items())),
        "sections": dict(sections),
        "compliance": dict(comp),
        "upcoming": upcoming,
        "overdue": overdue,
        "skill": skill_changelog(),
        "articles": [{k: a[k] for k in ("id", "title", "journal", "manuscript_id", "status", "n_authors",
                                         "current_round")} |
                     {"points": sum((r["review"] or {}).get("total", 0) for r in a["rounds"]),
                      "recommendation": next((r["recommendation"] for r in reversed(a["rounds"])
                                              if r.get("recommendation")), None),
                      "lessons": len(a["lessons_added"]),
                      "submitted": any(r.get("review_submitted") for r in a["rounds"])}
                     for a in arts],
    }


def article_dir(article_id: str) -> Path | None:
    if not re.fullmatch(r"[A-Za-z0-9._-]+", article_id or ""):
        return None
    d = ARTICLES / article_id
    return d if (d / "article.json").exists() else None


def round_dir(article_id: str, rnd: int | None = None) -> Path | None:
    d = article_dir(article_id)
    if not d:
        return None
    a = json.loads((d / "article.json").read_text(encoding="utf-8"))
    rnd = rnd or a.get("current_round", 1)
    for r in a.get("rounds", []):
        if r.get("round") == rnd:
            return d / r.get("folder", f"round-{rnd}")
    return d / f"round-{rnd}"


def update_round(article_id: str, rnd: int | None, **fields) -> bool:
    d = article_dir(article_id)
    if not d:
        return False
    f = d / "article.json"
    a = json.loads(f.read_text(encoding="utf-8"))
    rnd = rnd or a.get("current_round", 1)
    for r in a.get("rounds", []):
        if r.get("round") == rnd:
            r.update(fields)
            if fields.get("review_submitted") and a.get("status") in ("review-drafted", "reviewing", "in-review", "awaiting-manuscript"):
                a["status"] = "review-submitted"
            f.write_text(json.dumps(a, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            return True
    return False


def find_by_manuscript_id(ms_id: str):
    norm = lambda s: re.sub(r"[^A-Z0-9]", "", (s or "").upper())
    target = norm(ms_id)
    if not target:
        return None
    for a in all_articles():
        mid = norm(a.get("manuscript_id"))
        if mid and (mid == target or target.startswith(mid) or mid.startswith(target)):
            return a["id"]
    return None


def set_status(article_id: str, status: str) -> bool:
    d = article_dir(article_id)
    if not d:
        return False
    f = d / "article.json"
    a = json.loads(f.read_text(encoding="utf-8"))
    a["status"] = status
    f.write_text(json.dumps(a, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return True


def find_by_title(title):
    """The article whose title starts like this one (receipts often name only the title)."""
    key = re.sub(r"[^a-z0-9]", "", (title or "").lower())[:45]
    if len(key) < 20:
        return None
    for a in all_articles():
        if re.sub(r"[^a-z0-9]", "", (a.get("title") or "").lower())[:45] == key:
            return a["id"]
    return None
