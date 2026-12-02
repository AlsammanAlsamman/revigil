"""Data-integrity ("fabrication") screening of a manuscript's text, plus image forensics.

These are signals for a reviewer to look at, never proof of misconduct:
  stat_recompute   t / F / chi2 / r / z statistics whose reported P does not match the recomputed P
                   (statcheck-style; a decision error is when one side of 0.05 flips)
  or_ci_p          odds/hazard ratios with 95% CI whose reported P disagrees with the CI-derived P
  ci_symmetry      ratio CIs that are not symmetric on the log scale (typo or fabricated bounds)
  percent          "a/b (c%)" where c is not a/b
  grim             means of integer data (Likert, counts) impossible for the stated n
  terminal_digits  last digits of reported numbers far from uniform (chi-square)
  repeated_values  the same long number reported many times
  images           duplicated / rotated / cloned image regions (image_forensics.py, OpenCV optional)
"""
import json
import math
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from scipy import stats

NUM = r"[-−–]?\d+(?:\.\d+)?"
PVAL = r"[pP]\s*(?:-?value)?\s*([=<>≤≥])\s*(\d?\.\d+(?:\s*[×x]\s*10\s*[-−–]\s*\d+)?|\d(?:\.\d+)?\s*[eE]\s*[-−–]\s*\d+)"


def _f(s: str) -> float:
    s = s.replace("−", "-").replace("–", "-").replace(" ", "")
    m = re.match(r"([\d.]+)[×x]10-(\d+)", s)
    if m:
        return float(m.group(1)) * 10 ** -int(m.group(2))
    return float(s.replace("E", "e"))


def _decimals(raw: str | None) -> int | None:
    """Decimals as written ('0.050' -> 3); float() would drop the trailing zero."""
    m = re.fullmatch(r"\s*\d*\.(\d+)\s*", raw or "")
    return len(m.group(1)) if m else None


def _p_ok(rep_op: str, rep: float, calc: float, raw: str | None = None) -> tuple[bool, bool]:
    """(consistent, decision_error) allowing for rounding of the reported value as it was written."""
    dec = 3
    if rep_op in "<≤":
        ok = calc <= rep * 1.05
    elif rep_op in ">≥":
        ok = calc >= rep * 0.95
    else:
        digits = _decimals(raw) or (len(str(rep).split(".")[-1]) if "." in str(rep) else dec)
        digits = digits if rep >= 1e-3 else dec
        tol = 0.5 * 10 ** -digits if rep >= 1e-3 else rep * 0.6
        ok = abs(calc - rep) <= tol + 1e-12
    decision = (rep < 0.05 if rep_op in "=<≤" else False) != (calc < 0.05)
    return ok, (not ok) and decision


def stat_recompute(text: str) -> list:
    out = []
    pats = [
        ("t", rf"\bt\s*\(\s*(\d+(?:\.\d+)?)\s*\)\s*=\s*({NUM})\s*,?\s*{PVAL}"),
        ("F", rf"\bF\s*\(\s*(\d+)\s*,\s*(\d+(?:\.\d+)?)\s*\)\s*=\s*({NUM})\s*,?\s*{PVAL}"),
        ("chi2", rf"(?:χ2|χ²|chi2|chi-square|X2)\s*\(\s*(\d+)(?:\s*,\s*N\s*=\s*\d+)?\s*\)\s*=\s*({NUM})\s*,?\s*{PVAL}"),
        ("r", rf"\br\s*\(\s*(\d+)\s*\)\s*=\s*({NUM})\s*,?\s*{PVAL}"),
        ("z", rf"\b[zZ]\s*=\s*({NUM})\s*,?\s*{PVAL}"),
    ]
    for kind, pat in pats:
        for m in re.finditer(pat, text):
            g = m.groups()
            try:
                if kind == "t":
                    df, val, op, p = float(g[0]), abs(_f(g[1])), g[2], _f(g[3])
                    calc = 2 * stats.t.sf(val, df)
                elif kind == "F":
                    d1, d2, val, op, p = float(g[0]), float(g[1]), _f(g[2]), g[3], _f(g[4])
                    calc = stats.f.sf(val, d1, d2)
                elif kind == "chi2":
                    df, val, op, p = float(g[0]), _f(g[1]), g[2], _f(g[3])
                    calc = stats.chi2.sf(val, df)
                elif kind == "r":
                    df, r, op, p = float(g[0]), _f(g[1]), g[2], _f(g[3])
                    if abs(r) >= 1:
                        continue
                    tval = abs(r) * math.sqrt(df / (1 - r * r))
                    calc = 2 * stats.t.sf(tval, df)
                else:
                    val, op, p = abs(_f(g[0])), g[1], _f(g[2])
                    calc = 2 * stats.norm.sf(val)
            except (ValueError, ZeroDivisionError, OverflowError):
                continue
            ok, decision = _p_ok(op, p, calc, g[-1])
            if not ok:
                out.append({"text": m.group(0)[:160], "reported": f"P {op} {p:g}", "recomputed": f"{calc:.3g}",
                            "decision_error": bool(decision), "pos": m.start()})
    return out


def or_ci_p(text: str) -> tuple[list, list]:
    """Ratio estimate with 95% CI and P: P from the CI (log-scale SE) vs the reported P; CI symmetry."""
    n = r"(\d+(?:\.\d+)?)(?![\d.])"
    # the CI must be marked: in brackets after the estimate, or preceded by "95% CI"
    pat = re.compile(
        rf"\b(OR|HR|RR|odds ratio|hazard ratio|risk ratio)\s*[=:]?\s*{n}\s*[,;]?\s*"
        rf"(?:\(\s*(?:95\s*%\s*(?:CI|confidence interval)\s*[=:,]?\s*)?|\[\s*|95\s*%\s*(?:CI|confidence interval)\s*[=:,]?\s*)"
        rf"{n}\s*(?:[-–—]|to|,)\s*{n}\s*[)\]]?"
        rf"(?:[^.;]{{0,40}}?{PVAL})?", re.I)
    bad_p, asym = [], []
    for m in pat.finditer(text):
        try:
            est, lo, hi = float(m.group(2)), float(m.group(3)), float(m.group(4))
        except ValueError:
            continue
        if not (0 < lo < est < hi):
            if lo > 0 and hi > 0 and not (lo <= est <= hi):
                asym.append({"text": m.group(0)[:160], "issue": "estimate outside its CI", "pos": m.start()})
            continue
        llo, lhi, lest = math.log(lo), math.log(hi), math.log(est)
        mid = (llo + lhi) / 2
        width = lhi - llo
        if width > 0 and abs(mid - lest) / width > 0.12 and min(lo, hi, est) >= 0.1:
            asym.append({"text": m.group(0)[:160], "issue": "CI not symmetric on the log scale",
                         "expected_estimate": f"{math.exp(mid):.2f}", "pos": m.start()})
        if m.group(5):
            se = width / (2 * 1.959964)
            z = abs(lest) / se if se > 0 else 0
            calc = 2 * stats.norm.sf(z)
            p = _f(m.group(6))
            op = m.group(5)
            # CI bounds are rounded: accept anything within an order of magnitude for small P
            lo_ok = calc / 10 <= p <= calc * 10 if calc < 1e-3 else abs(calc - p) <= max(0.02, 0.5 * calc)
            if op in "<≤":
                lo_ok = calc <= p * 10
            if not lo_ok:
                bad_p.append({"text": m.group(0)[:200], "reported": f"P {op} {p:g}", "from_ci": f"{calc:.2g}",
                              "pos": m.start()})
    return bad_p, asym


def percent(text: str) -> list:
    out = []
    for m in re.finditer(r"\b(\d{1,6})\s*/\s*(\d{1,6})\s*\(\s*(\d+(?:\.\d+)?)\s*%\s*\)", text):
        a, b, c = int(m.group(1)), int(m.group(2)), float(m.group(3))
        if b == 0 or a > b:
            continue
        dec = len(m.group(3).split(".")[1]) if "." in m.group(3) else 0
        if abs(100 * a / b - c) > 0.5 * 10 ** -dec + 0.051:
            out.append({"text": m.group(0), "expected": f"{100 * a / b:.{dec}f}%", "pos": m.start()})
    return out


def grim(text: str) -> list:
    """GRIM: a mean of n integers must be k/n. Only applied when the text says the scale is integer."""
    if not re.search(r"likert|score[sd]? (from|on|ranging)|number of (items|children|visits)|count data", text, re.I):
        return []
    out = []
    for m in re.finditer(r"\b(?:M|mean)\s*=\s*(\d+\.\d{2})\b[^.;]{0,60}?\bn\s*=\s*(\d{1,3})\b", text):
        mean, n = float(m.group(1)), int(m.group(2))
        if n >= 100:
            continue
        ok = any(abs(round(mean * n + d) / n - mean) < 0.005 for d in (-1, 0, 1))
        if not ok:
            out.append({"text": m.group(0)[:160], "issue": f"no integer total over n={n} gives this mean",
                        "pos": m.start()})
    return out


def terminal_digits(text: str) -> dict:
    """Uniformity of the last digit (1-9) of numbers with >= 3 decimals.

    Only measured values carry uniform last digits; rounded values (0.25, 1.5) do not, so numbers with
    fewer than 3 decimals and trailing zeros are left out. A flag is a reason to ask for the raw data,
    nothing more. Most useful on supplementary tables (CSV) rather than prose."""
    from .refcheck import split_references
    text = split_references(text)[1]                       # body only: no DOIs, pages or volumes
    text = re.sub(r"10\.\d{4,9}/\S+", " ", text)          # DOIs left in the body
    nums = [m.group(1)[-1] for m in re.finditer(r"(?<![\w./])\d+\.(\d{3,})(?![\w./])", text)]
    nums = [d for d in nums if d != "0"]
    n = len(nums)
    if n < 90:
        return {"n": n, "note": "too few measured values for a meaningful test"}
    c = Counter(nums)
    obs = [c.get(str(d), 0) for d in range(1, 10)]
    chi2, p = stats.chisquare(obs)
    return {"n": n, "digits": "1-9", "counts": obs, "chi2": round(float(chi2), 2), "p": float(f"{p:.3g}"),
            "flag": bool(p < 1e-4)}


def repeated_values(text: str) -> list:
    c = Counter(re.findall(r"(?<![\w.])(\d+\.\d{3,})(?![\w.])", text))
    return [{"value": v, "times": k} for v, k in c.most_common(15) if k >= 4]


def _context(text: str, pos: int) -> str:
    return re.sub(r"\s+", " ", text[max(0, pos - 120):pos + 200])


def _digit_test(digits: list) -> dict:
    digits = [d for d in digits if d != "0"]
    if len(digits) < 90:
        return {"n": len(digits)}
    c = Counter(digits)
    obs = [c.get(str(d), 0) for d in range(1, 10)]
    chi2, p = stats.chisquare(obs)
    return {"n": len(digits), "counts": obs, "p": float(f"{p:.3g}"), "flag": bool(p < 1e-4)}


def csv_tables(prepared: Path) -> list:
    """Per supplementary table: last-digit uniformity of measured values and duplicated numeric rows."""
    import csv
    out = []
    for f in sorted(prepared.glob("*.csv"))[:60]:
        try:
            rows = list(csv.reader(f.open(encoding="utf-8", errors="replace")))
        except (OSError, csv.Error):
            continue
        digits, numrows = [], Counter()
        for row in rows[1:]:
            nums = [c.strip() for c in row if re.fullmatch(r"-?\d+\.\d{3,}", c.strip())]
            digits += [c[-1] for c in nums]
            if len(nums) >= 3:
                numrows[tuple(nums)] += 1
        dup = sum(k - 1 for k in numrows.values() if k > 1)
        t = _digit_test(digits)
        if t["n"] or dup:
            out.append({"file": f.name, "rows": len(rows) - 1, "duplicated_numeric_rows": dup, **t})
    return out


def run(round_dir: Path, text_file: Path | None = None, images: bool = True) -> dict:
    prepared = round_dir / "prepared"
    files = [text_file] if text_file else sorted(prepared.glob("*.txt"))
    text = "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in files if f and f.exists())
    stat = stat_recompute(text)
    orp, asym = or_ci_p(text)
    pc = percent(text)
    gr = grim(text)
    for lst in (stat, orp, asym, pc, gr):
        for x in lst:
            x["context"] = _context(text, x.pop("pos", 0))
    res = {
        "generated": datetime.now().isoformat(timespec="seconds"),
        "files": [f.name for f in files if f],
        "stat_recompute": stat, "or_ci_p": orp, "ci_symmetry": asym, "percent": pc, "grim": gr,
        "terminal_digits": terminal_digits(text), "repeated_values": repeated_values(text),
        "tables": csv_tables(prepared),
    }
    if images:
        res["images"] = run_images(round_dir)
    res["summary"] = {
        "p_mismatch": len(stat), "decision_errors": sum(x["decision_error"] for x in stat),
        "or_p_mismatch": len(orp), "ci_asymmetric": len(asym), "percent_errors": len(pc), "grim": len(gr),
        "digit_flag": res["terminal_digits"].get("flag", False), "repeated": len(res["repeated_values"]),
        "table_flags": sum(1 for t in res["tables"] if t.get("flag") or t["duplicated_numeric_rows"]),
        "image_findings": (res.get("images") or {}).get("n_findings", 0),
    }
    out = round_dir / "checks"
    out.mkdir(exist_ok=True)
    (out / "integrity.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    return res


def run_images(round_dir: Path) -> dict:
    from . import image_forensics as imf
    ms = [p for p in sorted((round_dir / "manuscript").glob("*")) if p.suffix.lower() in (".pdf", ".docx")]
    if not ms:
        return {"note": "no PDF/DOCX manuscript in round folder", "n_findings": 0}
    out = round_dir / "checks" / "images"
    summary = {"files": [], "n_findings": 0, "opencv": imf.cv2 is not None}
    for i, p in enumerate(ms):
        o = out / f"{i + 1}"
        try:
            imf.main(str(p), str(o))
            data = json.loads((o / "forensics.json").read_text(encoding="utf-8"))
        except Exception as e:
            summary["files"].append({"file": p.name, "error": str(e)[:200]})
            continue
        counts = {k: len(data.get(k, [])) for k in ("exact_duplicates", "near_duplicates", "feature_matches", "copy_move")}
        summary["n_findings"] += sum(counts.values())
        summary["files"].append({"file": p.name, "images": len(data.get("images", [])), "findings": counts,
                                 "folder": str(o.relative_to(round_dir))})
    return summary
