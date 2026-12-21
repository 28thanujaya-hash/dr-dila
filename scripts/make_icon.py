"""Make DILAS's icon files from the logo artwork (assets/artwork/01_DILAS_app_icon.png), or
draw the original placeholder tree if the artwork is missing. Also cuts the top-bar header.

Run from the repository root: python scripts/make_icon.py
Writes drdila/app/assets/drdila.png (512 px, for windows), drdila.ico (16 to 256 px, for the
Windows app, installer and shortcuts), installer-small.bmp and header.png (the top bar).
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "drdila" / "app" / "assets"
BLUE, WHITE = (31, 106, 138), (255, 255, 255)


def draw(size: int = 1024) -> Image.Image:
    s = size
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.22), fill=BLUE)
    w = max(2, int(s * 0.055))
    # Tips (y) and the tree: ((A,B),(C,D)) drawn left to right.
    x0, x1, x2, xt = s * 0.17, s * 0.37, s * 0.57, s * 0.80
    ya, yb, yc, yd = s * 0.22, s * 0.40, s * 0.60, s * 0.78
    yab, ycd = (ya + yb) / 2, (yc + yd) / 2
    yr = (yab + ycd) / 2

    def line(*pts):
        d.line(pts, fill=WHITE, width=w, joint="curve")
    line((x0, yr), (x1, yr))
    line((x1, yab), (x1, ycd))
    line((x1, yab), (x2, yab))
    line((x1, ycd), (x2, ycd))
    line((x2, ya), (x2, yb))
    line((x2, yc), (x2, yd))
    for y in (ya, yb, yc, yd):
        line((x2, y), (xt, y))
        r = s * 0.055
        d.ellipse([xt - r, y - r, xt + r, y + r], fill=WHITE)
    # Square off the line ends at the joins.
    for x, y in ((x1, yab), (x1, ycd), (x2, ya), (x2, yb), (x2, yc), (x2, yd), (x0, yr)):
        d.rectangle([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=WHITE)
    return im


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    art = OUT / "artwork"
    icon_art = art / "01_DILAS_app_icon.png"
    big = Image.open(icon_art).convert("RGBA").resize((1024, 1024), Image.LANCZOS) if icon_art.exists() else draw(1024)
    banner = art / "05_DILAS_header_banner_1600x200.png"
    if banner.exists():  # the banner's artwork ends near x = 850; the rest is plain blue, like the top bar
        Image.open(banner).convert("RGBA").crop((30, 22, 880, 178)).save(OUT / "header.png")
    big.resize((512, 512), Image.LANCZOS).save(OUT / "drdila.png")
    big.save(OUT / "drdila.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    # The installer's top-right picture (Inno Setup's small wizard image, 58 x 58 at 100 %).
    small = Image.new("RGB", (116, 116), "white")
    icon = big.resize((100, 100), Image.LANCZOS)
    small.paste(icon, (8, 8), icon)
    small.save(OUT / "installer-small.bmp")
    print("wrote", OUT / "drdila.png", OUT / "drdila.ico")


if __name__ == "__main__":
    main()
