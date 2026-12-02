"""Crop dashboard screenshots and put each in a light window frame with a shadow (for the README).

    python packaging/frame_screenshots.py <folder with raw-*.png>

The raw shots come from headless Edge on the demo workspace (revigil demo + the benchmark's
invented manuscript as prepared text), so they show no real article, author or mailbox.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"
CROPS = {  # name: (raw file, (left, top, right, bottom), window title)
    "overview": ("raw-overview.png", (0, 0, 1280, 640), "Revigil · Overview"),
    "article-checks": ("raw-article.png", (0, 0, 1280, 885), "Revigil · Article checks"),
    "ai-reading": ("raw-article.png", (36, 902, 1244, 1352), "Local AI reading · nothing leaves your computer"),
    "mail": ("raw-mail.png", (0, 0, 1280, 925), "Revigil · Mail & Web of Science"),
    "local-ai": ("raw-settings.png", (36, 780, 1244, 1328), "Settings · Local AI"),
    "cloud-providers": ("raw-settings2.png", (36, 1546, 1244, 2044), "Settings · Cloud AI (off by default)"),
    "cloud-setup": ("raw-csetup-ds.png", (281, 225, 999, 1175), "Setting up a cloud provider · warning, agreement, API key"),
    "cloud-confirm": ("raw-cconfirm.png", (281, 224, 999, 676), "Every article · confirm the journal allows it"),
    "agreement": ("raw-agree.png", (260, 113, 1019, 752), "First start · the reviewer agreement"),
}


def frame(im: Image.Image, title: str, width: int = 1200) -> Image.Image:
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    bar, pad, r = 34, 28, 12
    w, h = im.width, im.height + bar
    win = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    d = ImageDraw.Draw(win)
    d.rectangle((0, 0, w, bar), fill=(241, 243, 241))
    for i, c in enumerate(((237, 106, 94), (245, 191, 79), (98, 197, 84))):
        d.ellipse((14 + 20 * i, 11, 26 + 20 * i, 23), fill=c)
    try:
        font = ImageFont.truetype("segoeui.ttf", 14)
    except OSError:
        font = ImageFont.load_default()
    d.text((w / 2, bar / 2), title, fill=(90, 100, 95), anchor="mm", font=font)
    win.paste(im, (0, bar))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
    canvas = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((pad, pad + 6, pad + w, pad + h + 6), r, fill=(20, 40, 34, 70))
    canvas = Image.alpha_composite(canvas, shadow.filter(ImageFilter.GaussianBlur(10)))
    canvas.paste(win, (pad, pad), mask)
    ImageDraw.Draw(canvas).rounded_rectangle((pad, pad, pad + w - 1, pad + h - 1), r, outline=(214, 220, 216))
    return canvas


def main(raw: Path):
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (f, box, title) in CROPS.items():
        im = Image.open(raw / f).convert("RGB").crop(box)
        frame(im, title).save(OUT / f"{name}.png", optimize=True)
        print(name, (OUT / f"{name}.png").stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
