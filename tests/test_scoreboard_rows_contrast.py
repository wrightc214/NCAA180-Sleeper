"""Task 5.45: every text colour in the Starters/Bench rows keeps >= 4.5:1 on both row shades (panel and
--row-alt), light and dark, for each owner palette (standard / rg / by / none).

Row text: --ink (names, scores), --mute (position line, proj line, the unplayed "—"), and the final-score
over/under colour, color-mix(in srgb, var(--good|--bad) k%, var(--ink)) with k from 35 to 100 (scoreboard.js
cell()). Position chips (.sb) and the LIVE tag (.lv) carry their own backgrounds and aren't affected.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THEMES = {  # templates/weekly_report.html (built into every page head)
    "light": {"panel": "#ffffff", "ink": "#14213a", "mute": "#5d6a80"},
    "dark": {"panel": "#16213a", "ink": "#e8edf6", "mute": "#9aa7bd"},
}


def rgb(h):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def mix(a, b, wa):
    """color-mix(in srgb, a wa, b): straight interpolation of the sRGB channels."""
    return [x * wa + y * (1 - wa) for x, y in zip(a, b)]


def lum(c):
    v = [x / 255 for x in c]
    v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]


def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


class RowContrast(unittest.TestCase):
    def test_theme_values_match_the_page(self):
        page = (ROOT / "reports/scoreboard.html").read_text(encoding="utf-8")
        for t in THEMES.values():
            for k, v in t.items():
                self.assertIn(f"--{k}:{v}", page, (k, v))

    def test_all_row_text_on_both_shades(self):
        css = (ROOT / "reports/assets/scoreboard.css").read_text(encoding="utf-8")
        m = re.search(r"--row-alt:color-mix\(in srgb,var\(--panel\),var\(--ink\) (\d+(?:\.\d+)?)%\)", css)
        self.assertTrue(m, "--row-alt must be mixed from --panel and --ink")
        alt_pct = float(m.group(1)) / 100
        self.assertRegex(css, r"\.prs>\.pr:nth-child\(even\)\{background:var\(--row-alt\)\}")
        pal = json.loads((ROOT / "config/accessibility.json").read_text(encoding="utf-8"))["palettes"]
        low = []
        for theme, t in THEMES.items():
            panel, ink = rgb(t["panel"]), rgb(t["ink"])
            shades = {"panel": panel, "row-alt": mix(ink, panel, alt_pct)}
            self.assertGreater(ratio(shades["panel"], shades["row-alt"]), 1.03, f"{theme}: shading too faint to see")
            for name, p in pal.items():
                if name.startswith("_"):
                    continue
                colours = {"ink": ink, "mute": rgb(t["mute"])}
                for side in ("positive", "negative"):
                    for k in range(35, 101, 5):
                        colours[f"{side} {k}%"] = mix(rgb(p[theme][side]), ink, k / 100)
                for sname, bg in shades.items():
                    for cname, c in colours.items():
                        r = ratio(c, bg)
                        if r < 4.5:
                            low.append(f"{theme}/{name}: {cname} on {sname} = {r:.2f}")
        self.assertEqual(low, [])


if __name__ == "__main__":
    unittest.main()
