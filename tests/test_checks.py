"""Tests of the parsers and checks that need no network, mailbox or model."""
from revigil import integrity, mailwatch, refcheck, store


# ---- integrity ----
def test_p_value_trailing_zero_counts():
    # P = 0.050 is written to 3 decimals: a recomputed 0.0493 rounds to 0.049, so it is a mismatch
    ok, _ = integrity._p_ok("=", 0.05, 0.0493, "0.050")
    assert not ok
    ok, _ = integrity._p_ok("=", 0.05, 0.0493, "0.05")
    assert ok


def test_stat_recompute_flags_wrong_p():
    found = integrity.stat_recompute("The groups differed, t(38) = 2.10, P = 0.004.")
    assert len(found) == 1 and found[0]["decision_error"] is False


def test_stat_recompute_accepts_correct_p():
    assert integrity.stat_recompute("t(38) = 2.10, P = 0.042") == []


def test_percent():
    assert integrity.percent("41/120 (38%)")[0]["expected"] == "34%"
    assert integrity.percent("41/120 (34%)") == []


def test_grim():
    # n = 12: 41/12 = 3.42 and 42/12 = 3.50, so a mean of 3.47 is impossible
    assert len(integrity.grim("Scores on a Likert scale: M = 3.47, n = 12.")) == 1
    # n = 15: 52/15 = 3.4667 rounds to 3.47, so it is possible
    assert integrity.grim("Scores on a Likert scale: M = 3.47, n = 15.") == []


# ---- references ----
def test_numbered_citation_context_ignores_plain_numbers():
    body = "We used 3 replicates in 2 groups, as shown before. Insulin secretion falls [2]. Others agree [1-3]."
    ctx = refcheck._contexts(body, "x", 1, True)       # reference 2
    assert all("replicates" not in c for c in ctx)
    assert any("Insulin" in c for c in ctx) and any("Others agree" in c for c in ctx)


def test_cited_numbers_ranges():
    assert refcheck._cited_numbers("[1, 3-5]") == {1, 3, 4, 5}


def test_split_references_numbered():
    text = "Intro text.\nReferences\n" + "\n".join(f"{i}. Author{i} A. Title number {i}. J Ex. 2020;1:1-2." for i in range(1, 7))
    entries, body = refcheck.split_references(text)
    assert len(entries) == 6 and body.startswith("Intro")


# ---- mail ----
def test_classify_kinds():
    assert mailwatch.classify("Invitation to review manuscript ABC-D-26-00123", "") == "invitation"
    assert mailwatch.classify("Thank you for reviewing ABC-D-26-00123", "") == "receipt"
    assert mailwatch.classify("Reminder: review due for ABC-D-26-00123", "") == "reminder"
    assert mailwatch.classify("Call for papers: special issue", "review") is None


def test_split_id_rounds():
    assert mailwatch.split_id("ABC-D-26-00123R1") == ("ABC-D-26-00123", 2)
    assert mailwatch.split_id("ABC-D-26-00123") == ("ABC-D-26-00123", None)


def test_threads_group_by_manuscript():
    E = lambda k, kind, d, subj, ms: {"key": k, "kind": kind, "date": d, "subject": subj, "from": "ed@j.example",
                                      "manuscript_id": ms, "title": None, "journal": "J", "account": "a@x", "article": None}
    th = mailwatch.threads([
        E("1", "invitation", "2026-01-01T09:00", "Invitation to review ABC-D-26-00123", "ABC-D-26-00123"),
        E("2", "receipt", "2026-01-10T09:00", "Thank you for reviewing ABC-D-26-00123", "ABC-D-26-00123"),
        E("3", "decision", "2026-02-01T09:00", "Decision on ABC-D-26-00123: reject", "ABC-D-26-00123") | {"decision": "reject"},
    ])
    assert len(th) == 1
    g = th[0]
    assert g["status"] == "rejected" and g["wos"] == "ready" and g["last_receipt"] == "2"


def test_quoted_folder():
    assert mailwatch._quoted("Sent Items") == '"Sent Items"'
    assert mailwatch._quoted("INBOX") == "INBOX"


# ---- store ----
def test_placeholder_due_date_is_not_a_date():
    assert not store._dated("YYYY-MM-DD") and store._dated("2026-12-05")


# ---- local AI text helpers (no model needed) ----
def test_abstract_and_chunks():
    from pathlib import Path

    from revigil import aicheck
    text = (Path(__file__).parent.parent / "benchmarks" / "manuscript_a.txt").read_text(encoding="utf-8")
    ab = aicheck.abstract_of(text)
    assert ab.startswith("Background") and "Keywords" not in ab
    chunks = aicheck.body_chunks(text, size=2000)
    assert len(chunks) > 3 and all("Norman AW" not in c for c in chunks)   # the reference list is left out
