"""Benchmark local models on Revigil's own AI tasks and pick the default.

    python benchmarks/run.py [model ...]          # default: every model in revigil.ai.CATALOG that is installed

Uses two invented manuscripts (benchmarks/manuscript_a.txt with planted problems, manuscript_b.txt clean)
and the answers in gold.json. Writes benchmarks/results.json, benchmarks/RESULTS.md and the
scores the app shows (src/revigil/data/benchmark.json).

Score (0-100) = 15% overview + 35% consistency + 30% claims + 20% citations.
  consistency = 75% planted mismatches found + 25% no false alarms on the clean manuscript
Ties within 3 points go to the smaller download: it runs on more reviewers' computers.
"""
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
from revigil import ai, aicheck  # noqa: E402

GOLD = json.loads((HERE / "gold.json").read_text(encoding="utf-8"))
text = lambda name: (HERE / name).read_text(encoding="utf-8")


def bench(model: str) -> dict:
    res, speeds, json_ok, calls = {"model": model}, [], 0, 0

    def note(r):
        nonlocal json_ok, calls
        calls += 1
        json_ok += r.get("json") is not None
        if r.get("tokens_per_s"):
            speeds.append(r["tokens_per_s"])

    t0 = time.time()
    ai.chat(model, "Reply OK.", "OK?", num_ctx=2048)          # load the model before timing anything
    res["load_s"] = round(time.time() - t0, 1)
    t0 = time.time()

    g = GOLD["overview"]
    r = aicheck.overview(model, text(g["manuscript"]))
    note(r)
    ov = r.get("json") or {}
    blob = json.dumps(ov).lower()
    hits = {k: bool(re.search(g[k], blob)) for k in ("aim", "design", "sample")}
    hits["claims>=3"] = len(ov.get("main_claims") or []) >= 3
    res["overview"] = {"score": sum(hits.values()) / len(hits), "hits": hits}

    g = GOLD["consistency"]
    c = aicheck.consistency(model, text(g["manuscript"]))
    for x in c["calls"]:
        note(x)
    found = c["mismatches"]
    joined = [" ".join(str(v) for v in m.values()).lower() for m in found]
    hit = {name: any(re.search(p, j) for j in joined) for name, p in g["planted"].items()}
    recall = sum(hit.values()) / len(hit)
    extra = max(0, len(found) - len(hit) - 2)                   # a little slack: one issue can be split in two
    clean = aicheck.consistency(model, text(g["clean_manuscript"]))
    for x in clean["calls"]:
        note(x)
    n_clean = len(clean["mismatches"])
    specificity = max(0.0, 1 - 0.5 * n_clean - 0.25 * extra)
    res["consistency"] = {"score": 0.75 * recall + 0.25 * specificity, "found": hit, "reported": len(found),
                          "false_alarms_clean": n_clean, "clean_reported": clean["mismatches"][:5]}

    g = GOLD["claims"]
    cl = aicheck.claims(model, text(g["manuscript"]), [x["claim"] for x in g["items"]])
    for x in cl["calls"]:
        note(x)
    ok = [c["support"] in it["accept"] for c, it in zip(cl["claims"], g["items"])]
    res["claims"] = {"score": sum(ok) / len(ok), "verdicts": [c["support"] for c in cl["claims"]], "correct": ok}

    ok = []
    for it in GOLD["citations"]:
        r = aicheck.citation(model, it["sentence"], it["title"])
        note(r)
        ok.append((r.get("json") or {}).get("verdict") == it["gold"])
    res["citations"] = {"score": sum(ok) / len(ok), "correct": ok}

    res["score"] = round(100 * (0.15 * res["overview"]["score"] + 0.35 * res["consistency"]["score"]
                                + 0.30 * res["claims"]["score"] + 0.20 * res["citations"]["score"]), 1)
    res["json_valid"] = round(json_ok / calls, 2) if calls else None
    res["tokens_per_s"] = round(sum(speeds) / len(speeds), 1) if speeds else None
    res["task_seconds"] = round(time.time() - t0, 1)
    return res


def main():
    inst = {}
    for m in ai.installed():
        inst[m["tag"]] = inst[m["tag"].removesuffix(":latest")] = m["size_gb"]
    models = sys.argv[1:] or [m["tag"] for m in ai.CATALOG if m["tag"] in inst]
    out = {}
    for m in models:
        print(f"== {m}", flush=True)
        try:
            out[m] = bench(m)
            out[m]["size_gb"] = inst.get(m)
            print(f"   score {out[m]['score']}  ({out[m]['tokens_per_s']} tok/s, {out[m]['task_seconds']} s)", flush=True)
        except Exception as e:
            out[m] = {"model": m, "error": str(e)[:300]}
            print("   failed:", e, flush=True)
    (HERE / "results.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    ok = {k: v for k, v in out.items() if "score" in v}
    if not ok:
        return
    top = max(v["score"] for v in ok.values())
    best = min((v for v in ok.values() if v["score"] >= top - 3), key=lambda v: v.get("size_gb") or 99)
    app = {"date": time.strftime("%Y-%m-%d"), "recommended": best["model"],
           "models": {k: {"score": v["score"], "tokens_per_s": v["tokens_per_s"], "size_gb": v.get("size_gb")} for k, v in ok.items()}}
    (HERE.parent / "src" / "revigil" / "data" / "benchmark.json").write_text(json.dumps(app, indent=1), encoding="utf-8")
    rows = sorted(ok.values(), key=lambda v: -v["score"])
    md = ["# Local model benchmark", "", f"Run {app['date']} with `python benchmarks/run.py`. Recommended default: **{best['model']}**.", "",
          "| Model | Download | Score | Overview | Consistency (planted found / false alarms on clean) | Claims | Citations | Valid JSON | Speed |",
          "|---|---|---|---|---|---|---|---|---|"]
    for v in rows:
        c = v["consistency"]
        md.append(f"| {v['model']} | {v.get('size_gb')} GB | **{v['score']}** | {v['overview']['score']:.2f} | "
                  f"{sum(c['found'].values())}/{len(c['found'])} / {c['false_alarms_clean']} | {v['claims']['score']:.2f} | "
                  f"{v['citations']['score']:.2f} | {v['json_valid']:.0%} | {v['tokens_per_s']} tok/s |")
    (HERE / "RESULTS.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
