"""Move raw article files into an article's round folder and prepare them for review.

Usage:
    revigil prepare <article-id> [--round N] [--raw <folder>]

What it does (no AI involved):
  1. Moves every file in the raw inbox into articles/<id>/round-N/manuscript/.
     Zip archives are extracted there; the zip itself goes to round-N/source/.
  2. Extracts text from .docx/.pdf into round-N/prepared/*.txt
     (paragraphs, tables, captions, plus a word/reference count).
  3. Converts each .xlsx sheet to CSV and writes a short sheet summary.
  4. Reports image size and DPI for every figure (resolution check).
  5. Lists the files in article.json (manuscript_files) and sets status.
"""
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

from .config import ARTICLES, WORKSPACE

IMG_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif"}


def _rel(p: Path):
    """Path relative to the workspace when it is inside it."""
    try:
        return p.relative_to(WORKSPACE)
    except ValueError:
        return p


MAX_STEM = 70  # keep paths well under the Windows 260-character limit


def short_name(name: str) -> str:
    p = Path(name)
    stem = re.sub(r"\s+", " ", p.stem.replace("‑", "-").replace("‐", "-")).strip()
    return (stem[:MAX_STEM].rstrip(" ._-") + p.suffix) if len(stem) > MAX_STEM else stem + p.suffix


def safe_extract(zf: zipfile.ZipFile, dest: Path) -> list:
    """Extract members one by one, flattening folders and shortening long names.

    Returns (original, saved) pairs for every renamed file.
    """
    dest = dest.resolve()
    renamed = []
    for member in zf.infolist():
        if member.is_dir():
            continue
        orig = Path(member.filename).name
        if not orig or orig.startswith("__MACOSX") or "__MACOSX" in member.filename:
            continue
        name = short_name(orig)
        target = (dest / name).resolve()
        if not str(target).startswith(str(dest)):
            raise ValueError(f"Unsafe path in zip: {member.filename}")
        with zf.open(member) as src, open(target, "wb") as out:
            shutil.copyfileobj(src, out)
        if name != orig:
            renamed.append((orig, name))
    return renamed


def run_text(el) -> str:
    """Text of one docx XML element, keeping hyphens/tabs Word stores as elements."""
    tag = el.tag.split("}")[-1]
    if tag == "t":
        return el.text or ""
    if tag == "noBreakHyphen":
        return "-"
    if tag == "softHyphen":
        return ""
    if tag == "tab":
        return "\t"
    return ""


def make_preview(path: Path, outdir: Path, max_px: int = 2000) -> None:
    """Save a PNG preview of a TIFF/large image so it can be viewed quickly."""
    from PIL import Image

    outdir.mkdir(parents=True, exist_ok=True)
    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((max_px, max_px))
        im.save(outdir / f"{path.stem}.png")


def docx_text(path: Path) -> str:
    import docx  # python-docx

    d = docx.Document(str(path))
    out = []
    for block in d.element.body.iterchildren():
        tag = block.tag.split("}")[-1]
        if tag == "p":
            text = "".join(run_text(t) for t in block.iter())
            if text.strip():
                out.append(text)
        elif tag == "tbl":
            tbl = docx.table.Table(block, d)
            out.append("[TABLE]")
            for row in tbl.rows:
                cells = []
                for c in row.cells:
                    cells.append(c.text.strip().replace("\n", " "))
                out.append(" | ".join(cells))
            out.append("[/TABLE]")
    n_img = len([r for r in d.part.rels.values() if "image" in r.reltype])
    out.append(f"\n[embedded images: {n_img}]")
    return "\n".join(out)


def pdf_text(path: Path) -> str:
    import pymupdf

    with pymupdf.open(str(path)) as doc:
        return "\n".join(f"[PAGE {i + 1}]\n{p.get_text()}" for i, p in enumerate(doc))


def xlsx_prepare(path: Path, outdir: Path) -> str:
    import openpyxl

    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    lines = [f"# {path.name}"]
    for ws in wb.worksheets:
        rows = [[("" if v is None else str(v)) for v in r] for r in ws.iter_rows(values_only=True)]
        rows = [r for r in rows if any(c.strip() for c in r)]
        csv_path = outdir / f"{path.stem}__{re.sub(r'[^A-Za-z0-9]+', '_', ws.title)}.csv"
        import csv

        with open(csv_path, "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows(rows)
        lines.append(f"sheet '{ws.title}': {len(rows)} rows -> {csv_path.name}")
        for r in rows[:4]:
            lines.append("  " + " | ".join(r)[:300])
    return "\n".join(lines)


def image_info(path: Path) -> str:
    from PIL import Image

    with Image.open(path) as im:
        dpi = im.info.get("dpi", (None, None))
        w, h = im.size
        dpi_x = round(float(dpi[0])) if dpi[0] else None
        flag = ""
        if dpi_x is None or dpi_x < 300:
            flag = "  <-- below 300 dpi or unknown"
        width_in = f", {w / dpi_x:.1f} x {h / dpi_x:.1f} in" if dpi_x else ""
        return f"{path.name}: {w} x {h} px, dpi={dpi_x}{width_in}, mode={im.mode}{flag}"


def pptx_text(path: Path) -> str:
    from pptx import Presentation

    out = []
    for i, slide in enumerate(Presentation(str(path)).slides, 1):
        out.append(f"[SLIDE {i}]")
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                out.append(shape.text_frame.text)
    return "\n".join(out)


def extract_embedded_images(path: Path, outdir: Path) -> list:
    """Save images embedded in a .docx/.pptx and report their effective dpi.

    For .docx the printed size is read from the drawing extent (EMU), so the
    dpi reported is the resolution at which the figure is actually placed.
    """
    from PIL import Image

    EMU_PER_IN = 914400
    lines = []
    with zipfile.ZipFile(path) as zf:
        media = [n for n in zf.namelist() if "/media/" in n]
        if not media:
            return lines
        outdir.mkdir(parents=True, exist_ok=True)
        # docx: map media file -> placed width in inches
        placed = {}
        if path.suffix.lower() == ".docx" and "word/_rels/document.xml.rels" in zf.namelist():
            rels = zf.read("word/_rels/document.xml.rels").decode("utf-8", "ignore")
            rid2t = dict(re.findall(r'Id="(rId\d+)"[^>]*Target="(media/[^"]+)"', rels))
            rid2t.update({k: v for v, k in re.findall(r'Target="(media/[^"]+)"[^>]*Id="(rId\d+)"', rels)})
            doc = zf.read("word/document.xml").decode("utf-8", "ignore")
            for cx, rid in re.findall(r'<wp:extent cx="(\d+)"[^>]*/>.*?r:embed="(rId\d+)"', doc, re.S):
                if rid in rid2t:
                    placed["word/" + rid2t[rid]] = int(cx) / EMU_PER_IN
        for n in sorted(media, key=lambda s: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]):
            dest = outdir / Path(n).name
            dest.write_bytes(zf.read(n))
            try:
                with Image.open(dest) as im:
                    w, h = im.size
            except Exception:
                lines.append(f"{path.name}/{Path(n).name}: not a raster image")
                continue
            if n in placed and placed[n] > 0:
                eff = w / placed[n]
                flag = "  <-- below 300 dpi" if eff < 300 else ""
                lines.append(f"{path.name}/{Path(n).name}: {w} x {h} px, placed {placed[n]:.1f} in wide, effective dpi={eff:.0f}{flag}")
            else:
                lines.append(f"{path.name}/{Path(n).name}: {w} x {h} px")
    return lines


def word_stats(text: str) -> str:
    words = len(re.findall(r"\b\w+\b", text))
    years = [int(y) for y in re.findall(r"\((?:[^()]*?)(19\d\d|20\d\d)[a-z]?\)", text)]
    years += [int(y) for y in re.findall(r"[A-Z][a-z]+ et al\.,? (19\d\d|20\d\d)", text)]
    s = f"words: {words}"
    if years:
        old = sum(1 for y in years if y < 2016)
        s += f"; in-text citation years found: {len(years)}, median {sorted(years)[len(years) // 2]}, before 2016: {old}"
    return s


def prepare(article_id: str, rnd: int | None = None, raw: Path | None = None, out=print) -> str:
    """Move the files from raw/ (default: the round's inbox/) into the round folder and extract them.

    Returns the preparation report (also written to round-N/prepared/REPORT.md)."""
    art = ARTICLES / article_id
    meta_path = art / "article.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"{meta_path} not found; register the article first")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    rnd = rnd or meta.get("current_round", 1)
    rdir = art / f"round-{rnd}"
    man, src, prep = rdir / "manuscript", rdir / "source", rdir / "prepared"
    for d in (man, src, prep):
        d.mkdir(parents=True, exist_ok=True)

    raw = Path(raw) if raw else rdir / "inbox"
    for f in sorted(raw.iterdir()) if raw.exists() else []:
        if f.is_dir():
            continue
        if f.suffix.lower() == ".zip":
            with zipfile.ZipFile(f) as zf:
                renamed = safe_extract(zf, man)
            if renamed:
                with open(rdir / "FILE_NAMES.md", "a", encoding="utf-8") as fh:
                    fh.write("# Files renamed on extraction (original -> saved)\n\n")
                    fh.writelines(f"- {o}\n  -> {s}\n" for o, s in renamed)
            shutil.move(str(f), src / f.name)
            out(f"extracted {f.name} -> {_rel(man)}")
        else:
            shutil.move(str(f), man / f.name)
            out(f"moved {f.name} -> {_rel(man)}")

    # authors' response letters belong in their own folder
    resp = rdir / "response-to-reviewers"
    for p in list(man.iterdir()):
        if p.is_file() and re.search(r"response|rebuttal|reply to|point.by.point", p.name, re.I):
            resp.mkdir(exist_ok=True)
            shutil.move(str(p), resp / p.name)
            out(f"moved {p.name} -> {_rel(resp)}")

    files = sorted(p for p in man.rglob("*") if p.is_file())
    files += sorted(p for p in resp.glob("*") if p.is_file()) if resp.exists() else []
    report = ["# Preparation report", ""]
    figs = []
    for p in files:
        ext = p.suffix.lower()
        try:
            if ext == ".docx":
                t = docx_text(p)
                (prep / f"{p.stem}.txt").write_text(t, encoding="utf-8")
                report.append(f"{p.name}: text -> prepared/{p.stem}.txt ({word_stats(t)})")
            elif ext == ".pdf":
                t = pdf_text(p)
                (prep / f"{p.stem}.txt").write_text(t, encoding="utf-8")
                report.append(f"{p.name}: text -> prepared/{p.stem}.txt ({word_stats(t)})")
            elif ext == ".pptx":
                t = pptx_text(p)
                (prep / f"{p.stem}.txt").write_text(t, encoding="utf-8")
                report.append(f"{p.name}: text -> prepared/{p.stem}.txt")
            elif ext in {".xlsx", ".xlsm"}:
                report.append(xlsx_prepare(p, prep))
            elif ext in IMG_EXT:
                figs.append(image_info(p))
                if ext in {".tif", ".tiff"} or p.stat().st_size > 3_000_000:
                    make_preview(p, prep / "previews")
            if ext in {".docx", ".pptx"}:
                figs += extract_embedded_images(p, prep / "figures" / p.stem)
        except Exception as e:  # keep going; report the failure
            report.append(f"{p.name}: FAILED ({e})")
    if figs:
        report += ["", "## Figures (resolution check)"] + figs
    (prep / "REPORT.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    out("\n".join(report))

    entry = next((r for r in meta["rounds"] if r["round"] == rnd), None)
    if entry is None:
        entry = {"round": rnd, "folder": f"round-{rnd}"}
        meta["rounds"].append(entry)
    entry["manuscript_files"] = [str(p.relative_to(rdir)).replace("\\", "/") for p in files]
    if meta.get("status") == "awaiting-manuscript":
        meta["status"] = "in-review"
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
