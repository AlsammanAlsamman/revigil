"""AI-assisted reading of a manuscript, with a local model only (see ai.py).

The model never writes the review. It points the reviewer at places to check:
  overview      aim, design, sample sizes and the main claims, as the authors state them
  consistency   numbers or statements in the abstract that the body contradicts
                (a changed n, P value, percentage or direction of effect: careless or fabricated data)
  claims        is each main claim backed by a result in the text, only weakly, or not at all?
  citations     does the cited paper (Crossref title) plausibly support the sentence that cites it?
                (needs the reference check to have run first)

Everything is a signal for the reviewer, never a verdict.
"""
import json
import re
from datetime import datetime
from pathlib import Path

from . import ai
from .config import load_settings

SYSTEM = ("You help a scientific peer reviewer read a confidential manuscript carefully. Report only what the text "
          "itself shows. Quote short exact phrases from the text as evidence. Never invent numbers, claims or "
          "references. If something is not in the text, say so. Answer in the JSON format requested.")
CHUNK = 18000          # characters per piece of body text (fits a 16k-token context with room to spare)


# ---- text helpers ----
def abstract_of(text: str) -> str:
    m = re.search(r"(?im)^\s*(abstract|summary)\s*:?\s*$", text[:20000])
    if m:
        rest = text[m.end():m.end() + 6000]
        # the end of the abstract: a "Keywords:" line or a heading alone on its line. Not the labels of a
        # structured abstract ("Background: ...", "Methods: ..."), which have text after them.
        stop = re.search(r"(?im)^\s*(?:key\s?words?\s*[:.]|(?:1\.?\s+)?(?:introduction|background)\s*$)", rest)
        return rest[:stop.start() if stop else 3500].strip()
    return text[:3000].strip()


def without_abstract(text: str) -> str:
    """The text with its abstract taken out, so the body is not compared with the abstract it contains."""
    ab = abstract_of(text)
    return text.replace(ab, " ", 1) if ab and len(ab) < len(text) / 2 else text


def body_chunks(text: str, size: int = CHUNK) -> list:
    """Body text split on paragraph boundaries, the reference list left out."""
    from .refcheck import split_references
    body = split_references(text)[1] or text
    paras, chunks, cur = re.split(r"\n\s*\n|\n(?=[A-Z][^\n]{0,80}\n)", body), [], ""
    for p in paras:
        if len(cur) + len(p) > size and cur:
            chunks.append(cur)
            cur = ""
        cur += p + "\n\n"
    if cur.strip():
        chunks.append(cur)
    return chunks


# ---- tasks (each is one or more calls to the local model) ----
OVERVIEW_SCHEMA = {"type": "object", "properties": {
    "aim": {"type": "string"}, "design": {"type": "string"},
    "sample_sizes": {"type": "array", "items": {"type": "string"}},
    "main_claims": {"type": "array", "items": {"type": "string"}}},
    "required": ["aim", "design", "sample_sizes", "main_claims"]}


def overview(model: str, text: str) -> dict:
    prompt = ("From the abstract and the start of this manuscript, give: the aim (one sentence), the study design "
              "(one sentence), every sample size stated (e.g. 'n = 120 patients'), and the main claims the authors "
              "make (3 to 6 short sentences, in their words).\n\n=== MANUSCRIPT START ===\n" + text[:14000])
    return ai.chat(model, SYSTEM, prompt, OVERVIEW_SCHEMA)


CONSIST_SCHEMA = {"type": "object", "properties": {"mismatches": {"type": "array", "items": {"type": "object", "properties": {
    "abstract_says": {"type": "string"}, "text_says": {"type": "string"}, "issue": {"type": "string"}},
    "required": ["abstract_says", "text_says", "issue"]}}}, "required": ["mismatches"]}


def consistency(model: str, text: str, size: int = CHUNK) -> dict:
    abstract = abstract_of(text)
    found, calls = [], []
    for ch in body_chunks(without_abstract(text), size):
        prompt = ("Compare the ABSTRACT with this PART of the manuscript body. List every place where they disagree: "
                  "a different number (sample size, percentage, P value, effect size, follow-up time), a different "
                  "direction of an effect, or a result in the abstract that this part reports differently. Quote both "
                  "sides exactly. Ignore rounding differences and things this part does not mention. If there is no "
                  "disagreement, return an empty list.\n\n=== ABSTRACT ===\n" + abstract + "\n\n=== PART OF THE BODY ===\n" + ch)
        r = ai.chat(model, SYSTEM, prompt, CONSIST_SCHEMA)
        calls.append(r)
        found += ((r.get("json") or {}).get("mismatches") or [])
    # the same disagreement reported from two pieces: keep one
    seen, uniq = set(), []
    for x in found:
        k = re.sub(r"\W+", "", (x.get("abstract_says") or "").lower())[:60]
        if k and k not in seen:
            seen.add(k)
            uniq.append(x)
    return {"mismatches": uniq, "calls": calls}


CLAIMS_SCHEMA = {"type": "object", "properties": {"claims": {"type": "array", "items": {"type": "object", "properties": {
    "claim": {"type": "integer"}, "support": {"type": "string", "enum": ["supported", "weak", "contradicted", "not_here"]},
    "evidence": {"type": "string"}}, "required": ["claim", "support", "evidence"]}}}, "required": ["claims"]}
# "not_here" (this piece does not mention the claim) never replaces anything: a claim no piece backs stays "not_found"
_RANK = {"contradicted": 3, "supported": 2, "weak": 1, "not_here": 0, "not_found": 0}


def claims(model: str, text: str, main_claims: list, size: int = CHUNK) -> dict:
    """Per claim, the strongest verdict over all pieces of the body."""
    if not main_claims:
        return {"claims": []}
    listed = "\n".join(f"{i + 1}. {c}" for i, c in enumerate(main_claims))
    best = {i: {"claim": c, "support": "not_found", "evidence": ""} for i, c in enumerate(main_claims)}
    calls = []
    for ch in body_chunks(text, size):
        prompt = ("For each numbered CLAIM, judge this PART of the manuscript: 'supported' (a result here, with data, "
                  "backs it), 'weak' (only partly: smaller effect, subgroup only, no statistics, or the data show "
                  "association while the claim says cause), 'contradicted' (the data here say otherwise) or 'not_here'. "
                  "Quote the evidence exactly.\n\n=== CLAIMS ===\n" + listed + "\n\n=== PART OF THE BODY ===\n" + ch)
        r = ai.chat(model, SYSTEM, prompt, CLAIMS_SCHEMA)
        calls.append(r)
        for x in (r.get("json") or {}).get("claims") or []:
            i = (x.get("claim") or 0) - 1
            if i in best and _RANK.get(x.get("support"), 0) > _RANK.get(best[i]["support"], 0):
                best[i].update(support=x["support"], evidence=x.get("evidence", ""))
    return {"claims": list(best.values()), "calls": calls}


CITE_SCHEMA = {"type": "object", "properties": {
    "verdict": {"type": "string", "enum": ["supports", "unrelated", "unclear"]}, "reason": {"type": "string"}},
    "required": ["verdict", "reason"]}


def citation(model: str, sentence: str, title: str) -> dict:
    prompt = ("A manuscript sentence cites a paper. From the paper's TITLE alone, is the paper plausibly a source for "
              "what the sentence states ('supports'), clearly about something else ('unrelated'), or can you not tell "
              "('unclear')? Give a one-sentence reason.\n\nSENTENCE: " + sentence[:600] + "\nCITED PAPER TITLE: " + title[:300])
    return ai.chat(model, SYSTEM, prompt, CITE_SCHEMA, num_ctx=4096)


def citations(model: str, round_dir: Path, limit: int = 40, progress=None) -> list:
    f = round_dir / "checks" / "references.json"
    if not f.exists():
        return []
    refs = [r for r in json.loads(f.read_text(encoding="utf-8")).get("references", [])
            if r.get("found_title") and r.get("cited_in")][:limit]
    out = []
    for i, r in enumerate(refs):
        v = (citation(model, r["cited_in"][0], r["found_title"]).get("json") or {})
        out.append({"n": r["n"], "sentence": r["cited_in"][0], "title": r["found_title"],
                    "verdict": v.get("verdict", "unclear"), "reason": v.get("reason", "")})
        if progress:
            progress(i + 1, len(refs))
    return out


# ---- the check, as the dashboard runs it ----
def run(round_dir: Path, model: str | None = None, progress=None, engine: str = "local", consent: dict | None = None) -> dict:
    """engine "local" (default) or a cloud provider ("claude", "openai", "deepseek"). A cloud engine needs the
    per-article consent the server recorded after the reviewer confirmed the journal allows it."""
    settings = load_settings()
    if engine == "local":
        if settings.get("ai_backend", "local") != "local":
            raise RuntimeError("Local AI is switched off in Settings.")
        model = model or ai.status(settings)["model"]
        if not model:
            raise RuntimeError("No local model installed yet: choose one in Settings → Local AI.")
        size, label = CHUNK, model
    else:
        from . import cloud
        st = cloud.status(settings).get(engine)
        if not st or not st["ready"]:
            raise RuntimeError("this cloud AI is not set up: Settings → Cloud AI")
        if not consent or consent.get("provider") != engine:
            raise PermissionError("no per-article confirmation for this cloud AI")
        cloud.CONSENT.set(consent)
        label = f"{st['name']} · {st['model']}"
        model, size = f"{engine}::{st['model']}", 150_000      # large context: the body in one or two pieces
    files = sorted((round_dir / "prepared").glob("*.txt"), key=lambda p: -p.stat().st_size)[:1]
    if not files:
        raise RuntimeError("no prepared text: prepare the manuscript files first")
    text = files[0].read_text(encoding="utf-8", errors="replace")
    step = lambda i: progress and progress(i, 4)
    step(0)
    ov = overview(model, text).get("json") or {}
    step(1)
    cons = consistency(model, text, size)
    step(2)
    cl = claims(model, text, ov.get("main_claims") or [], size)
    step(3)
    cites = citations(model, round_dir)
    step(4)
    res = {
        "generated": datetime.now().isoformat(timespec="seconds"), "model": label, "engine": engine, "file": files[0].name,
        "overview": ov, "mismatches": cons["mismatches"], "claims": cl["claims"], "citations": cites,
        "summary": {"mismatches": len(cons["mismatches"]),
                    "claims_weak": sum(c["support"] in ("weak", "not_found") for c in cl["claims"]),
                    "claims_contradicted": sum(c["support"] == "contradicted" for c in cl["claims"]),
                    "citations_unrelated": sum(c["verdict"] == "unrelated" for c in cites),
                    "model": label, "engine": engine},
        "note": ("Local model output: signals to check by reading the manuscript, not findings." if engine == "local" else
                 f"Cloud AI output ({label}). The manuscript was sent to {engine} after your confirmation on "
                 f"{(consent or {}).get('at', '?')}. Signals to check, not findings."),
    }
    if engine != "local":
        res["consent"] = consent
    d = round_dir / "checks"
    d.mkdir(exist_ok=True)
    (d / "ai.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    return res
