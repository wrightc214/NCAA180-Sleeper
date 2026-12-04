"""Display-size copies of the trophy art (task 5.40). CWD-independent.

Pages show trophies at <= 300 CSS px (config/trophies.json display.export), so they load
assets/trophies-web/<same path> at WEB_PX (2x the largest display width) instead of the 1200 px
masters. The masters stay: Sleeper engraving (trophies.engrave_png) draws on them. Full-size art on
the page made the Conference Championships "save image" run out of memory on iPhones (15 trophies
= ~22 megapixels decoded). Run after adding or replacing trophy art; tests/test_trophy_web.py fails
in the PR check when a master has no web copy.
"""
import json
import os
import sys

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ART = os.path.join(ROOT, "assets", "trophies")
WEB = os.path.join(ROOT, "assets", "trophies-web")


def web_px():
    d = json.load(open(os.path.join(ROOT, "config", "trophies.json")))["display"]
    return 2 * max(int(d.get(k, 0)) for k in ("list", "champion", "export"))


def masters():
    for dp, dn, fn in os.walk(ART):
        for f in fn:
            if f.lower().endswith(".png"):
                yield os.path.relpath(os.path.join(dp, f), ART)


def build(force=False):
    px, made = web_px(), 0
    for rel in sorted(masters()):
        src, out = os.path.join(ART, rel), os.path.join(WEB, rel)
        if os.path.exists(out) and not force and os.path.getmtime(out) >= os.path.getmtime(src):
            continue
        im = Image.open(src).convert("RGBA")
        if max(im.size) > px:
            im.thumbnail((px, px), Image.LANCZOS)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        # 256-colour palette (alpha kept): the art is flat colour, ~12 KB a copy instead of ~80 KB.
        # Palette entries within a few levels of one of the master's flat fills snap back to it exactly,
        # so shared colours (the plaque #CFD4D8, team fills) match the master and the HTML plaque.
        q = im.quantize(256, method=Image.Quantize.FASTOCTREE)
        flat = [c for n, c in (Image.open(src).convert("RGB").getcolors(1 << 24) or []) if n > 2000]
        pal = q.getpalette()
        for i in range(0, len(pal), 3):
            c = tuple(pal[i:i + 3])
            near = min(flat, key=lambda f: sum(abs(a - b) for a, b in zip(c, f)), default=None)
            if near is not None and max(abs(a - b) for a, b in zip(c, near)) <= 4:
                pal[i:i + 3] = near
        q.putpalette(pal)
        q.save(out, optimize=True)
        made += 1
    print(f"Trophy web copies: {made} written ({px} px max)")


if __name__ == "__main__":
    build(force="--force" in sys.argv)
