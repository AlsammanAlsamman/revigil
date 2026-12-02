"""Build the app icons from packaging/icon-source.jpg.

    python packaging/make_icons.py

Writes src/revigil/assets/: icon-1024.png, icon-256.png, favicon.png, revigil.ico.
The detailed artwork is used from 48 px up; 16-32 px get a plain bold "R" in the same
green, because the eye and hands turn to mush at tray size.
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "src" / "revigil" / "assets"
GREEN = (31, 107, 92)


def tile(src: Path) -> Image.Image:
    im = Image.open(src).convert("RGB")
    a = np.asarray(im).astype(int)
    # the green tile: blue-green pixels, clearly different from the grey background
    green = (a[..., 1] - a[..., 0] > 40) & (a[..., 1] > 70)
    ys, xs = np.where(green)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    side = max(x1 - x0, y1 - y0)
    im = im.crop((x0, y0, x0 + side, y0 + side)).resize((1024, 1024), Image.LANCZOS).convert("RGBA")
    mask = Image.new("L", (4096, 4096), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 4095, 4095), radius=int(4096 * 0.22), fill=255)
    im.putalpha(mask.resize((1024, 1024), Image.LANCZOS))
    return im


def simple(size: int) -> Image.Image:
    big = 512
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, big - 1, big - 1), radius=int(big * 0.22), fill=GREEN + (255,))
    for name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            font = ImageFont.truetype(name, int(big * 0.72))
            break
        except OSError:
            font = ImageFont.load_default()
    d.text((big / 2, big / 2 + big * 0.02), "R", font=font, fill="white", anchor="mm")
    return im.resize((size, size), Image.LANCZOS)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    t = tile(HERE / "icon-source.jpg")
    t.save(OUT / "icon-1024.png")
    t.resize((256, 256), Image.LANCZOS).save(OUT / "icon-256.png")
    simple(64).save(OUT / "favicon.png")
    simple(64).save(OUT / "tray.png")
    sizes = [16, 24, 32, 48, 64, 128, 256]
    frames = [simple(s) if s <= 32 else t.resize((s, s), Image.LANCZOS) for s in sizes]
    frames[-1].save(OUT / "revigil.ico", format="ICO", sizes=[(s, s) for s in sizes], append_images=frames[:-1])
    print("icons written to", OUT)


if __name__ == "__main__":
    main()
