"""Build a demo data folder with made-up articles, checks and e-mails, for screenshots and trying the dashboard.

Everything here is fictional: no real article, author, journal manuscript or address.

    python -m revigil.demo <folder>          # writes <folder>/articles and <folder>/home
    set REVIGIL_ARTICLES=<folder>/articles
    set REVIGIL_HOME=<folder>/home
    set REVIGIL_PORT=4399
    python -m revigil
"""
import json
import sys
from pathlib import Path

GEN = "2026-11-18T10:00:00"


def _review(w, r, d, verdict):
    intro = {"major": "The manuscript is interesting, but it has a number of weaknesses that should be addressed.",
             "minor": "The manuscript is clear and could benefit from some adjustments before publication."}[verdict]
    body = [intro, "", "Writing"]
    body += [f"{i}. Example comment on the writing, number {i}." for i in range(1, w + 1)]
    body += ["", "Results"] + [f"{i}. Example comment on the results, number {i}." for i in range(w + 1, w + r + 1)]
    body += ["", "Discussion"] + [f"{i}. Example comment on the discussion, number {i}."
                                  for i in range(w + r + 1, w + r + d + 1)]
    return "\n".join(body) + "\n"


def _compliance(done, partly, not_done):
    rows = ["| # | Earlier comment | Status |", "|---|---|---|"]
    n = 1
    for status, k in (("Done", done), ("Partly", partly), ("Not done", not_done)):
        for _ in range(k):
            rows.append(f"| {n} | Example earlier comment {n} | {status} |")
            n += 1
    return "\n".join(rows) + "\n"


INTEGRITY = {
    "generated": GEN,
    "stat_recompute": [{"text": "t(38) = 2.10, P = 0.004", "recomputed": 0.042, "decision_error": False}],
    "or_ci_p": [{"text": "OR 1.45 (95% CI 1.02-2.06), P = 0.21", "from_ci": 0.038}],
    "ci_symmetry": [], "percent": [{"text": "41 of 120 (38%)", "expected": "34.2%"}], "grim": [],
    "terminal_digits": {"n": 160, "p": 0.41, "flag": False}, "repeated_values": [], "tables": [],
    "summary": {"p_mismatch": 1, "decision_errors": 0, "or_p_mismatch": 1, "ci_asymmetric": 0, "percent_errors": 1,
                "grim": 0, "digit_flag": False, "repeated": 0, "table_flags": 0, "image_findings": 0},
}
REFS = {
    "generated": GEN, "numbered": True,
    "summary": {"ok": 38, "mismatch": 2, "not_found": 1, "retracted": 0, "concern": 1, "no_lookup": 0,
                "references": 42, "checked": 42, "uncited": 1, "recent_5y_pct": 45, "median_year": 2020,
                "future_dated": 0},
    "references": [
        {"n": 7, "status": "mismatch", "entry": "Example A, Sample B (2019) A made-up title about field trials. J Example Sci 12:1-10",
         "issues": ["year 2019 vs 2018 in Crossref"], "found_title": "A made-up title about field trials", "found_year": 2018,
         "cited_in": ["An example sentence that cites reference 7."]},
        {"n": 15, "status": "concern", "entry": "Demo C et al. (2021) Another invented paper. Example Reports 4:22",
         "retraction": "Expression of concern published 2026", "cited_in": ["A second example sentence [15]."]},
        {"n": 31, "status": "not_found", "entry": "Placeholder D (2017) A reference that cannot be found. Unknown Journal",
         "cited_in": []},
    ],
}
AUTHORS = {
    "generated": GEN,
    "summary": {"authors": 4, "found": 4, "with_retractions": 0, "ambiguous": 1, "self_citations": 5,
                "references": 42, "self_citation_pct": 12, "coi": 0},
    "authors": [
        {"name": "Alex Example", "found": True, "works": 86, "citations": 2140, "h_index": 24, "institution": "Example University",
         "topics": ["crop genetics"], "orcid": True, "candidates": 1, "retracted": 0},
        {"name": "Sam Sample", "found": True, "works": 31, "citations": 610, "h_index": 13, "institution": "Demo Institute",
         "topics": ["statistics"], "candidates": 3, "retracted": 0},
        {"name": "Kim Placeholder", "found": True, "works": 12, "citations": 140, "h_index": 6, "institution": "Example University",
         "candidates": 1, "retracted": 0},
        {"name": "Lee Demo", "found": True, "works": 54, "citations": 1320, "h_index": 19, "institution": "Sample College",
         "candidates": 1, "retracted": 0},
    ],
}

ARTICLES = [
    {"id": "2026-09-demo-crop-yield", "title": "Demo article: yield stability of an example crop", "journal": "Example Journal",
     "manuscript_id": "EXJ-D-26-00123", "field": "plant genetics", "status": "review-submitted",
     "authors": ["Alex Example", "Sam Sample", "Kim Placeholder", "Lee Demo"],
     "lessons_added": ["Check that every P value matches its test statistic."],
     "rounds": [
         {"round": 1, "manuscript_version": "1.0", "invite_accepted": "2026-09-02", "due_date": "2026-09-20",
          "review_submitted": "2026-09-18", "recommendation": "major revision", "wos_sent": "2026-09-18",
          "review": (3, 8, 4, "major")},
         {"round": 2, "manuscript_version": "2.0", "invite_accepted": "2026-11-01", "due_date": "2026-11-15",
          "review_submitted": "2026-11-12", "recommendation": "minor revision", "wos_sent": "2026-11-12",
          "review": (1, 3, 1, "minor"), "compliance": (11, 3, 1)}]},
    {"id": "2026-10-demo-cohort-study", "title": "Demo article: a made-up cohort study", "journal": "Sample Reports",
     "manuscript_id": "SR-2026-04567", "field": "epidemiology", "status": "review-drafted",
     "authors": ["(9 authors)"], "lessons_added": [],
     "rounds": [{"round": 1, "manuscript_version": "1.0", "invite_accepted": "2026-11-10", "due_date": "2026-11-28",
                 "recommendation": "major revision", "review": (4, 9, 5, "major"), "checks": True}]},
    {"id": "2026-11-demo-gene-network", "title": "Demo article: an invented gene network", "journal": "Demo Genetics",
     "manuscript_id": None, "field": "genomics", "status": "invited", "authors": ["(6 authors)"], "lessons_added": [],
     "rounds": [{"round": 1, "manuscript_version": "1.0", "invite_accepted": "2026-11-17", "due_date": "2026-12-05"}]},
]

E = lambda key, kind, date, subject, ms, art, journal, title=None, **kw: {
    "key": key, "kind": kind, "date": date, "subject": subject, "from": f"editor@{journal.lower().replace(' ', '-')}.example",
    "manuscript_id": ms, "article": art, "journal": journal, "title": title, "wos": None, **kw}
T1, T2, T4 = "Yield stability of an example crop", "A made-up cohort study", "An invented sample survey"
EVENTS = [
    # accepted after two rounds; the final receipt already went to Web of Science
    E("d1", "invitation", "2026-09-01T09:00:00", "Invitation to review a manuscript for Example Journal", "EXJ-D-26-00123", "2026-09-demo-crop-yield", "Example Journal", T1),
    E("d2", "receipt", "2026-09-18T16:00:00", f'Example Journal: Thank you for your review on "{T1}"', None, "2026-09-demo-crop-yield", "Example Journal", T1),
    E("d3", "decision", "2026-10-02T10:00:00", "Decision on EXJ-D-26-00123: major revision", "EXJ-D-26-00123", "2026-09-demo-crop-yield", "Example Journal", T1, decision="revise"),
    E("d4", "revision", "2026-11-01T09:00:00", "Invitation to re-review a revised manuscript EXJ-D-26-00123R1", "EXJ-D-26-00123R1", "2026-09-demo-crop-yield", "Example Journal", T1),
    E("d5", "receipt", "2026-11-12T15:40:00", "Thank you for reviewing EXJ-D-26-00123R1", "EXJ-D-26-00123R1", "2026-09-demo-crop-yield", "Example Journal", T1, wos="sent", wos_sent="2026-11-19"),
    E("d6", "decision", "2026-11-19T11:00:00", "Acceptance of manuscript you reviewed - EXJ-D-26-00123R1", "EXJ-D-26-00123R1", "2026-09-demo-crop-yield", "Example Journal", T1, decision="accept"),
    # review sent; waits for the final decision before Web of Science
    E("d7", "invitation", "2026-11-03T09:00:00", "Invitation to review SR-2026-04567", "SR-2026-04567", "2026-10-demo-cohort-study", "Sample Reports", T2),
    E("d8", "reminder", "2026-11-14T08:00:00", "Reminder: review due for SR-2026-04567", "SR-2026-04567", "2026-10-demo-cohort-study", "Sample Reports", T2),
    E("d9", "reminder", "2026-11-17T08:00:00", "Second reminder: review due for SR-2026-04567", "SR-2026-04567", "2026-10-demo-cohort-study", "Sample Reports", T2),
    E("d10", "receipt", "2026-11-19T11:05:00", "Thank you for your review of SR-2026-04567", "SR-2026-04567", "2026-10-demo-cohort-study", "Sample Reports", T2),
    # rejected: final decision in, ready to send
    E("d11", "invitation", "2026-10-05T09:00:00", "Review invitation: DL-2026-0777", "DL-2026-0777", None, "Demo Letters", T4),
    E("d12", "receipt", "2026-10-20T09:00:00", "Thank you for reviewing DL-2026-0777", "DL-2026-0777", None, "Demo Letters", T4),
    E("d13", "decision", "2026-11-18T09:00:00", "Final decision on DL-2026-0777", "DL-2026-0777", None, "Demo Letters", T4, decision="reject"),
    # new invitation
    E("d14", "invitation", "2026-11-16T09:12:00", "Invitation to review manuscript DG-2026-0991", "DG-2026-0991", "2026-11-demo-gene-network", "Demo Genetics", "An invented gene network"),
]


def build(base: Path) -> None:
    arts, home = base / "articles", base / "home"
    arts.mkdir(parents=True, exist_ok=True)
    home.mkdir(parents=True, exist_ok=True)
    for a in ARTICLES:
        d = arts / a["id"]
        meta = {k: v for k, v in a.items() if k != "rounds"}
        meta["current_round"] = len(a["rounds"])
        meta["rounds"] = []
        for r in a["rounds"]:
            rd = d / f"round-{r['round']}"
            rd.mkdir(parents=True, exist_ok=True)
            if "review" in r:
                (rd / "review.txt").write_text(_review(*r["review"]), encoding="utf-8")
            if "compliance" in r:
                (rd / "compliance.md").write_text(_compliance(*r["compliance"]), encoding="utf-8")
            if r.get("checks"):
                (rd / "checks").mkdir(exist_ok=True)
                for name, obj in (("integrity", INTEGRITY), ("references", REFS), ("authors", AUTHORS)):
                    (rd / "checks" / f"{name}.json").write_text(json.dumps(obj, indent=1), encoding="utf-8")
            meta["rounds"].append({k: v for k, v in r.items() if k not in ("review", "compliance", "checks")}
                                  | {"folder": f"round-{r['round']}"})
        (d / "article.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    acc = {"email": "reviewer@example.com", "imap_host": "imap.gmail.com", "imap_port": 993, "smtp_host": "smtp.gmail.com",
           "smtp_port": 465, "folder": "INBOX", "enabled": True, "scanned_once": True, "last_ok": "2026-11-20 09:00",
           "access": {"ok": True, "imap": True, "smtp": True, "message": "Access confirmed.", "at": "2026-11-20 08:55"}}
    (home / "settings.json").write_text(json.dumps({"accounts": [acc], "wos_from": acc["email"], "wos_mode": "ask",
                                                    "notify_emails": ["assistant@example.com"]}, indent=1), encoding="utf-8")
    (home / "mail_events.json").write_text(json.dumps([e | {"account": acc["email"], "folder": "INBOX"} for e in EVENTS],
                                                      indent=1), encoding="utf-8")


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else "revigil-demo"))
    print("demo data written")
