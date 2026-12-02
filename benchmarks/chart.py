"""Draw the benchmark as a scorecard SVG for the README, in a light and a dark version.

    python benchmarks/chart.py      # reads benchmarks/results.json, writes docs/benchmark-light.svg / -dark.svg

One measure (the score) as sorted horizontal bars; the default model is the stronger green.
Colours were checked with the dataviz palette validator (lightness, chroma, CVD, contrast);
every bar carries its value, and the README table below the chart gives the exact numbers.
"""
import json
import sys
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
from revigil.ai import CATALOG  # noqa: E402

THEMES = {
    "light": {"bg": "#ffffff", "ink": "#1d2421", "muted": "#66706b", "line": "#e4e8e5", "track": "#eef2ef",
              "best": "#00775A", "bar": "#43A986", "pill_bg": "#e3f1ec", "pill_ink": "#00664d",
              "good": "#1f7a3a", "warn": "#a35f00", "bad": "#b3261e"},
    "dark": {"bg": "#0d1117", "ink": "#e6edf3", "muted": "#9198a1", "line": "#262c33", "track": "#161b22",
             "best": "#32B385", "bar": "#177D5C", "pill_bg": "#12302a", "pill_ink": "#5fd3a8",
             "good": "#7fd49a", "warn": "#f0b35a", "bad": "#f28b82"},
}
W, ROW, TOP = 980, 54, 118
COL = {"rank": 28, "name": 58, "bar": 372, "bar_w": 200, "found": 668, "fa": 764, "size": 858, "speed": 924}
SHORT = {"Gemma terms of use": "Gemma terms", "Llama 3.2 community license": "Llama 3.2 license"}


def rows():
    res = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
    app = json.loads((HERE.parent / "src" / "revigil" / "data" / "benchmark.json").read_text(encoding="utf-8"))
    meta = {m["tag"]: m for m in CATALOG}
    out = []
    for tag, r in res.items():
        if "score" not in r:
            continue
        c = r["consistency"]
        out.append({"tag": tag, "name": meta.get(tag, {}).get("name", tag), "maker": meta.get(tag, {}).get("maker", ""),
                    "license": meta.get(tag, {}).get("license", ""), "score": r["score"],
                    "found": sum(c["found"].values()), "planted": len(c["found"]), "fa": c["false_alarms_clean"],
                    "size": r.get("size_gb"), "speed": r.get("tokens_per_s"), "default": tag == app.get("recommended")})
    return sorted(out, key=lambda x: (-x["score"], x["size"] or 99)), app.get("date", "")


def svg(theme: str) -> str:
    t, (data, date) = THEMES[theme], rows()
    H = TOP + ROW * len(data) + 58
    font = "font-family=\"-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif\""
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" {font} role="img" '
         f'aria-labelledby="t d"><title id="t">Local models on Revigil\'s reviewer tasks</title>'
         f'<desc id="d">Benchmark scores 0 to 100: ' + "; ".join(f"{r['name']} {r['score']:g}" for r in data) + '</desc>',
         f'<rect width="{W}" height="{H}" rx="14" fill="{t["bg"]}" stroke="{t["line"]}"/>',
         f'<text x="28" y="40" font-size="19" font-weight="700" fill="{t["ink"]}">Local models on Revigil\'s reviewer tasks</text>',
         f'<text x="28" y="63" font-size="12.5" fill="{t["muted"]}">Score 0–100 on invented manuscripts with planted errors · '
         f'open models under 8 GB, run with Ollama · {escape(date)}</text>']
    hy = TOP - 16
    for x, label, anchor in ((COL["name"], "Model", "start"), (COL["bar"], "Score", "start"),
                             (COL["found"], "Errors found", "middle"), (COL["fa"], "False alarms*", "middle"),
                             (COL["size"], "Download", "middle"), (COL["speed"], "Speed", "middle")):
        s.append(f'<text x="{x}" y="{hy}" font-size="11" font-weight="600" fill="{t["muted"]}" text-anchor="{anchor}" '
                 f'letter-spacing=".4">{label.upper()}</text>')
    s.append(f'<line x1="24" x2="{W - 24}" y1="{TOP - 6}" y2="{TOP - 6}" stroke="{t["line"]}"/>')
    for i, r in enumerate(data):
        y = TOP + i * ROW
        cy = y + ROW / 2
        if r["default"]:
            s.append(f'<rect x="16" y="{y + 3}" width="{W - 32}" height="{ROW - 6}" rx="10" fill="{t["pill_bg"]}" opacity=".55"/>')
        s.append(f'<text x="{COL["rank"]}" y="{cy + 5}" font-size="14" font-weight="700" fill="{t["muted"]}">{i + 1}</text>')
        s.append(f'<text x="{COL["name"]}" y="{cy - 3}" font-size="14.5" font-weight="700" fill="{t["ink"]}">{escape(r["name"])}</text>')
        if r["default"]:
            nx = COL["name"] + 8 + 8.2 * len(r["name"])
            s.append(f'<rect x="{nx}" y="{cy - 17}" width="58" height="18" rx="9" fill="{t["best"]}"/>'
                     f'<text x="{nx + 29}" y="{cy - 4}" font-size="10.5" font-weight="700" fill="#ffffff" text-anchor="middle" '
                     f'letter-spacing=".5">DEFAULT</text>')
        s.append(f'<text x="{COL["name"]}" y="{cy + 14}" font-size="11.5" fill="{t["muted"]}">{escape(r["tag"])} · '
                 f'{escape(r["maker"])} · {escape(SHORT.get(r["license"], r["license"]))}</text>')
        bw = COL["bar_w"] * r["score"] / 100
        s.append(f'<rect x="{COL["bar"]}" y="{cy - 7}" width="{COL["bar_w"]}" height="14" rx="4" fill="{t["track"]}"/>')
        s.append(f'<rect x="{COL["bar"]}" y="{cy - 7}" width="{bw:.1f}" height="14" rx="4" fill="{t["best"] if r["default"] else t["bar"]}"/>')
        s.append(f'<text x="{COL["bar"] + COL["bar_w"] + 10}" y="{cy + 5}" font-size="14" font-weight="700" '
                 f'fill="{t["ink"]}">{r["score"]:g}</text>')
        fc = t["good"] if r["found"] == r["planted"] else t["warn"] if r["found"] else t["bad"]
        mark = "✓" if r["found"] == r["planted"] else "!" if r["found"] else "✗"
        s.append(f'<text x="{COL["found"]}" y="{cy + 5}" font-size="14" font-weight="600" fill="{fc}" text-anchor="middle">'
                 f'{mark} {r["found"]}/{r["planted"]}</text>')
        ac = t["good"] if r["fa"] == 0 else t["warn"] if r["fa"] <= 3 else t["bad"]
        amark = "✓" if r["fa"] == 0 else "!"
        s.append(f'<text x="{COL["fa"]}" y="{cy + 5}" font-size="14" font-weight="600" fill="{ac}" text-anchor="middle">'
                 f'{amark} {r["fa"]}</text>')
        s.append(f'<text x="{COL["size"]}" y="{cy + 5}" font-size="13.5" fill="{t["ink"]}" text-anchor="middle">{r["size"]:g} GB</text>')
        s.append(f'<text x="{COL["speed"]}" y="{cy + 5}" font-size="13.5" fill="{t["ink"]}" text-anchor="middle">'
                 f'{r["speed"]:.0f}<tspan font-size="11" fill="{t["muted"]}"> tok/s</tspan></text>')
        if i < len(data) - 1:
            s.append(f'<line x1="24" x2="{W - 24}" y1="{y + ROW}" y2="{y + ROW}" stroke="{t["line"]}"/>')
    s.append(f'<text x="28" y="{H - 32}" font-size="11.5" fill="{t["muted"]}">Errors found: the 4 mismatches planted between '
             f'abstract and results · * False alarms: mismatches reported on a clean manuscript that has none</text>')
    s.append(f'<text x="28" y="{H - 14}" font-size="11.5" fill="{t["muted"]}">Speed on one NVIDIA RTX 4000 Ada (20 GB); '
             f'a laptop CPU is several times slower. Reproduce: python benchmarks/run.py</text>')
    s.append("</svg>")
    return "\n".join(s)


def main():
    out = HERE.parent / "docs"
    out.mkdir(exist_ok=True)
    for theme in THEMES:
        (out / f"benchmark-{theme}.svg").write_text(svg(theme), encoding="utf-8")
        print(out / f"benchmark-{theme}.svg")


if __name__ == "__main__":
    main()
