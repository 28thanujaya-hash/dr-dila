"""Cut every picture the app and the installer use from the DILAS logo set in
drdila/app/assets/artwork/, or draw the original placeholder tree if the set is missing.

Run from the repository root: python scripts/make_icon.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parents[1] / "drdila" / "app" / "assets"
ART = OUT / "artwork"
BLUE, WHITE = (31, 106, 138), (255, 255, 255)
# The logo set, by the name each piece has in artwork/.
ICON = "01_DILAS_app_icon.png"
HEADER = "02_DILAS_header_light_transparent.png"  # light lettering, for the app's navy top bar
NAVY, PALE = (16, 41, 65), (236, 240, 244)
TEAL, EDGE = (0, 165, 146), (176, 190, 202)
SIDE = "06_DILAS_installer_side.png"
ABOUT = "08_DILAS_about.png"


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


def _open(name: str) -> Image.Image | None:
    p = ART / name
    return Image.open(p).convert("RGBA") if p.exists() else None


def _trim(im: Image.Image) -> Image.Image:
    """Cut the empty space away, so the picture fills whatever room it is given."""
    box = im.getchannel("A").getbbox()
    return im.crop(box) if box else im


# Every size Windows asks for, up to 200 % display scaling.
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)


def _thicken(mark: Image.Image, by: int) -> Image.Image:
    """Heavier strokes, so the mark survives being drawn a few pixels wide. Colours do not change."""
    if by < 1:
        return mark
    room = Image.new("RGBA", (mark.width + by * 2, mark.height + by * 2), (0, 0, 0, 0))
    room.paste(mark, (by, by))
    dark = Image.new("L", room.size, 0)
    teal = Image.new("L", room.size, 0)
    src, dk, tl = room.load(), dark.load(), teal.load()
    for y in range(room.height):
        for x in range(room.width):
            r, g, b, a = src[x, y]
            if a > 127:
                (tl if g > 100 else dk)[x, y] = 255
    out = Image.new("RGBA", room.size, (0, 0, 0, 0))
    for mask, colour in ((dark, NAVY), (teal, TEAL)):
        out.paste(colour + (255,), (0, 0), mask.filter(ImageFilter.MaxFilter(by * 2 + 1)))
    # The original on top keeps the crossing of the two halves where the artwork has it.
    out.alpha_composite(room)
    return out


def tile(mark: Image.Image, size: int) -> Image.Image:
    """The app icon: the mark on a white rounded tile. Without the tile its navy half vanishes on a dark wallpaper."""
    s = 1024
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    edge = max(8, round(s / size)) if size < 64 else 10  # at least one real pixel, to show on a white wallpaper
    ImageDraw.Draw(im).rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.18), fill=WHITE, outline=EDGE, width=edge)
    small = size <= 32
    mark = _thicken(mark, {16: 14, 20: 14, 24: 12, 32: 8}.get(size, 0))
    room = round(s * (0.8 if size == 16 else 0.86 if small else 0.78))
    mark = mark.resize((round(mark.width * room / max(mark.size)), round(mark.height * room / max(mark.size))), Image.LANCZOS)
    im.alpha_composite(mark, ((s - mark.width) // 2, (s - mark.height) // 2))
    return im.resize((size, size), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    art = _open(ICON)
    big = _trim(art) if art else draw(1024)
    square = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))  # the mark, centred, with a little air
    fit = big.copy()
    fit.thumbnail((940, 940), Image.LANCZOS)
    square.paste(fit, ((1024 - fit.width) // 2, (1024 - fit.height) // 2), fit)
    icons = [tile(big, n) if art else big.resize((n, n), Image.LANCZOS) for n in ICO_SIZES]
    (tile(big, 512) if art else big.resize((512, 512), Image.LANCZOS)).save(OUT / "drdila.png")
    icons[-1].save(OUT / "drdila.ico", sizes=[(n, n) for n in ICO_SIZES], append_images=icons[:-1])

    header = _open(HEADER)
    if header:  # the lockup for the top bar: the mark, DILAS, the rule and the subtitle
        # On the navy bar the mark's navy half would disappear, so it is drawn in the set's pale
        # colour instead, exactly as the installer's navy side panel draws it. The teal is untouched.
        px = header.load()
        for y in range(header.height):
            for x in range(header.width):
                r, g, b, a = px[x, y]
                if a and abs(r - NAVY[0]) < 40 and abs(g - NAVY[1]) < 40 and abs(b - NAVY[2]) < 40:
                    px[x, y] = PALE + (a,)
        art = _trim(header)
        pad = round(art.height * 0.07)  # a little air, so nothing touches the edge of the bar
        room = Image.new("RGBA", (art.width + pad * 2, art.height + pad * 2), (0, 0, 0, 0))
        room.paste(art, (pad, pad), art)
        room.save(OUT / "header.png")

    about = _open(ABOUT)
    if about:
        about.convert("RGB").save(OUT / "about.png")

    # The installer's top-right picture (Inno Setup's small wizard image, 58 x 58 at 100 %).
    small = Image.new("RGB", (116, 116), "white")
    icon = square.resize((100, 100), Image.LANCZOS)
    small.paste(icon, (8, 8), icon)
    small.save(OUT / "installer-small.bmp")
    # The installer's side panel (164 x 314 at 100 %), already drawn at that size.
    side = _open(SIDE)
    if side:
        side.convert("RGB").save(OUT / "installer-side.bmp")
    print("wrote", ", ".join(sorted(p.name for p in OUT.iterdir() if p.is_file() and p.suffix != ".md")))


if __name__ == "__main__":
    main()
