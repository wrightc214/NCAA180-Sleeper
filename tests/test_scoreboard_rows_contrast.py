"""Tasks 5.45 / 5.45.1: every text colour on the Starters/Bench player cards keeps >= 4.5:1 on the card background
(--card), light and dark, for each owner palette (standard / rg / by / none).

Card text: --ink (name, score), --mute (POS · TEAM, projection, game line, the unplayed "—", the grey live dot),
the injury tags (--inj-q Questionable, --inj-d Doubtful, --bad Out / IR / PUP / SUS), and the over/under colour on
final scores and live projections, color-mix(in srgb, var(--good|--bad) k%, var(--ink)) with k from 35 to 100
(scoreboard.js tint()). Position pills (.sb) carry their own backgrounds and aren't affected.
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
CSS = (ROOT / "reports/assets/scoreboard.css").read_text(encoding="utf-8")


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


def board_vars():
    """{'light': {...}, 'dark': {...}} of the #board custom properties (light rule, then the dark overrides)."""
    rules = re.findall(r"(?:^|\})\s*([^{}]*#board)\{(--card:[^}]*)\}", CSS)
    self_ = {}
    for sel, body in rules:
        theme = "dark" if 'data-theme="dark"' in sel else "light"
        if 'not([data-theme="light"])' in sel:
            continue  # same values as :root[data-theme="dark"] (checked below)
        self_[theme] = dict(re.findall(r"--([\w-]+):([^;]+)", body))
    return self_


class CardContrast(unittest.TestCase):
    def test_theme_values_match_the_page(self):
        page = (ROOT / "reports/scoreboard.html").read_text(encoding="utf-8")
        for t in THEMES.values():
            for k, v in t.items():
                self.assertIn(f"--{k}:{v}", page, (k, v))

    def test_dark_overrides_agree(self):
        m = re.findall(r'#board\{(--card:[^}]*)\}', CSS)
        self.assertEqual(len(m), 3, m)  # light, prefers-dark, data-theme=dark
        self.assertEqual(m[1], m[2])

    def test_all_card_text_on_card_background(self):
        v = board_vars()
        self.assertEqual(set(v), {"light", "dark"})
        pal = json.loads((ROOT / "config/accessibility.json").read_text(encoding="utf-8"))["palettes"]
        live_mix = re.search(r"background: color-mix\(in srgb, var\(--card\), var\(--panel\) (\d+)%\)", CSS)
        self.assertIsNotNone(live_mix)
        low = []
        for theme, t in THEMES.items():
            m = re.fullmatch(r"color-mix\(in srgb,var\(--panel\),var\(--ink\) (\d+(?:\.\d+)?)%\)", v[theme]["card"])
            self.assertTrue(m, (theme, v[theme]["card"]))
            panel, ink = rgb(t["panel"]), rgb(t["ink"])
            card = mix(ink, panel, float(m.group(1)) / 100)
            self.assertGreater(ratio(panel, card), 1.08, f"{theme}: card too faint to see on the board")
            for name, p in pal.items():
                if name.startswith("_"):
                    continue
                colours = {"ink": ink, "mute": rgb(t["mute"]), "inj-q": rgb(v[theme]["inj-q"]),
                           "inj-d": rgb(v[theme]["inj-d"]), "inj-o (--bad)": rgb(p[theme]["negative"])}
                for side in ("positive", "negative"):
                    for k in range(35, 101, 5):
                        colours[f"{side} {k}%"] = mix(rgb(p[theme][side]), ink, k / 100)
                live = mix(panel, card, int(live_mix.group(1)) / 100)
                for bg_name, bg in (("card", card), ("live card", live)):
                    for cname, c in colours.items():
                        r = ratio(c, bg)
                        if r < 4.5:
                            low.append(f"{theme}/{name}: {cname} on {bg_name} = {r:.2f}")
        self.assertEqual(low, [])

    def test_injury_steps_are_distinct(self):
        # yellow -> orange -> red: Q and D tags are told apart by letter, but shouldn't look the same either
        v = board_vars()
        for theme in v:
            q, d = rgb(v[theme]["inj-q"]), rgb(v[theme]["inj-d"])
            self.assertGreater(sum(abs(a - b) for a, b in zip(q, d)), 60, theme)


if __name__ == "__main__":
    unittest.main()
