"""Task 5.40: Postseason page live layer on the real page with mocked Sleeper/ESPN, plus the
Conference Championships save (no silent failure). Opt-in like the other browser checks.
Local runs without Playwright's Chromium: PW_CHROMIUM=/path/to/chrome."""
import copy
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.environ.get('RUN_SCOREBOARD_BROWSER_TESTS') == '1', 'opt-in browser checks')
class PostseasonLiveBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright

        class Quiet(SimpleHTTPRequestHandler):
            def log_message(self, *a): pass
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, directory=str(ROOT)))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.pw = sync_playwright().start()
        exe = os.environ.get('PW_CHROMIUM')
        cls.browser = cls.pw.chromium.launch(args=['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu'],
                                             **({'executable_path': exe} if exe else {}))
        cls.fixture = json.loads((ROOT / 'tests/fixtures/scoreboard-week06.json').read_text())
        base6 = json.loads((ROOT / 'data/scoreboard/2026/week-06.json').read_text())
        index = json.loads((ROOT / 'data/scoreboard/index.json').read_text())
        wk13 = json.loads((ROOT / 'data/scoreboard/2026/week-13.json').read_text())
        # the real week-13 games, with the fixture's projections/players so the model has data
        cls.base = {**wk13, 'projections': base6['projections'], 'player_info': base6['player_info']}
        cls.idx = {**index, 'week': 13, 'weeks': sorted(set(index['weeks']) | {13})}
        cls.teams = {p['team'] for p in base6['player_info'].values() if p['team']}

    @classmethod
    def tearDownClass(cls):
        cls.browser.close(); cls.pw.stop(); cls.server.shutdown()

    def open(self, width, state):
        page = self.browser.new_page(viewport={'width': width, 'height': 1200}, service_workers='block', accept_downloads=True)
        page.add_init_script("try{sessionStorage.setItem('ncaa180.push.snooze','1')}catch(e){}")
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        fx = self.fixture

        def api(route):
            u = route.request.url
            if '/matchups/' in u:
                data = copy.deepcopy(fx['rosters'])
                if state == 'pre':
                    for r in data: r['players_points'] = {k: 0 for k in r.get('players_points', {})}; r['points'] = 0
            elif '/stats/' in u: data = {} if state == 'pre' else fx['stats']
            else: data = {'scoring_settings': fx['scoring']}
            route.fulfill(content_type='application/json', body=json.dumps(data))

        def espn(route):
            st = {'pre': {'period': 0, 'displayClock': '0:00', 'type': {'state': 'pre', 'completed': False}},
                  'live': {'period': 2, 'displayClock': '7:30', 'type': {'state': 'in', 'completed': False}},
                  'done': {'period': 4, 'displayClock': '0:00', 'type': {'state': 'post', 'completed': True}}}[state]
            data = {'season': {'year': 2026}, 'week': {'number': 13}, 'events': [{'id': 'x', 'date': '2026-12-06T18:00:00Z', 'status': st,
                    'competitions': [{'competitors': [{'team': {'abbreviation': t}} for t in self.teams]}]}]}
            route.fulfill(content_type='application/json', body=json.dumps(data))
        page.route('https://api.sleeper.app/**', api)
        page.route('https://site.api.espn.com/**', espn)
        page.route('https://fonts.googleapis.com/**', lambda r: r.abort())
        page.route('https://fonts.gstatic.com/**', lambda r: r.abort())
        page.route('**/scoreboard/index.json', lambda r: r.fulfill(content_type='application/json', body=json.dumps(self.idx)))
        page.route('**/week-13.json', lambda r: r.fulfill(content_type='application/json', body=json.dumps(self.base)))
        page.goto(f'http://127.0.0.1:{self.server.server_port}/reports/postseason.html')
        page.wait_for_function("/updated|as of/.test(document.querySelector('.lv-status')?.textContent||'')", timeout=30000)
        return page, errors

    def rows(self, page, sel):
        return page.eval_on_selector_all(sel, """els => els.map(r => ({side: r.dataset.side,
            top: r.querySelector('.bk-pt b, .pts b')?.textContent, bottom: r.querySelector('.bk-pt small, .pts small')?.textContent,
            fade: r.classList.contains('lv-fade'), op: parseFloat(getComputedStyle(r).getPropertyValue('--lv-op') || 1),
            lop: parseFloat(getComputedStyle(r.querySelector('img') || r).opacity)}))""")

    def test_playoff_list_hidden_on_current_season(self):
        page, errors = self.open(1300, 'pre')
        self.assertEqual(page.locator('section#playoff').count(), 0)
        self.assertEqual(page.locator('section#bracket').count(), 1)
        self.assertEqual(errors, [])
        page.close()

    def test_pregame_shows_projections(self):
        for width in (1300, 400):
            with self.subTest(width=width):
                page, errors = self.open(width, 'pre')
                rows = self.rows(page, '.bk-g[data-gid] .bk-row[data-side], #bowls .bk-gc[data-gid]:not([data-final]) .bk-row[data-side]')
                live13 = [r for r in rows if r['bottom'] == 'PROJ']
                # Every unplayed game shows projections; the count follows the current
                # postseason week in the committed data, so don't pin it to week 13.
                self.assertGreaterEqual(len(live13), 2)
                self.assertTrue(all(re.fullmatch(r'\d+\.\d', r['top']) for r in live13), live13[:3])
                self.assertFalse(any(r['fade'] for r in rows))
                self.assertIn('projections until kickoff', page.locator('.lv-status').inner_text())
                self.assertEqual(errors, [])
                page.close()

    def test_live_scores_and_fading(self):
        for width in (1300, 400):
            with self.subTest(width=width):
                page, errors = self.open(width, 'live')
                rows = self.rows(page, '.bk-row[data-side]')
                live = [r for r in rows if (r['bottom'] or '').startswith('PROJ ')]
                self.assertGreaterEqual(len(live), 32)
                self.assertTrue(all(re.fullmatch(r'-?\d+\.\d\d', r['top']) for r in live), live[:3])
                self.assertGreaterEqual(page.locator('.bk-g.st-live, .bk-card.st-live').count(), 16)
                # one full-colour side per two-team game, the other faded no further than the eliminated look
                # (the row fades by colour mixing; its logo by its own opacity, never below loser_logo_opacity)
                for r in rows:
                    self.assertGreaterEqual(r['op'], 0.35 - 1e-6)
                    self.assertGreaterEqual(r['lop'], 0.6 - 1e-6)
                faded = [r for r in rows if r['fade']]
                self.assertTrue(any(r['lop'] < 1 for r in faded))
                self.assertTrue(any(r['fade'] for r in rows))
                nit = self.rows(page, '#nit .bk-gc[data-gid]:not([data-final]) .bk-row[data-side]')
                self.assertTrue(nit and all((r['bottom'] or '').startswith('PROJ ') for r in nit if r['top']))
                self.assertGreaterEqual(page.locator('#nit .bk-row.lv-lead').count(), 1)
                self.assertIn('Live scores', page.locator('.lv-status').inner_text())
                self.assertEqual(errors, [])
                page.close()

    def test_done_unsettled_says_unofficial(self):
        page, errors = self.open(400, 'done')
        gids = [g['id'] for g in self.base['games'] if g['round'] == 'Bowl']
        texts = page.eval_on_selector_all('#bowls .bk-gc[data-gid] .bk-fs', 'els => els.map(e => [e.closest("[data-gid]").dataset.gid, e.textContent])')
        wk13 = [t for g, t in texts if g in gids]
        self.assertTrue(wk13 and all(t.startswith('Unofficial') for t in wk13), wk13)
        self.assertTrue(all(t == 'Upcoming' for g, t in texts if g not in gids))  # later weeks untouched
        rows = self.rows(page, '#bowls .bk-gc[data-gid]:not([data-final]) .bk-row[data-side]')
        self.assertTrue(any(r['bottom'] == '' and re.fullmatch(r'-?\d+\.\d\d', r['top'] or '') for r in rows))
        self.assertEqual(errors, [])
        page.close()

    def test_ccg_save_image_finishes(self):
        page, errors = self.open(400, 'pre')
        dialogs = []
        page.on('dialog', lambda d: (dialogs.append(d.message), d.dismiss()))
        page.evaluate("document.getElementById('ccg').classList.remove('closed')")
        with page.expect_download(timeout=60000) as dl:
            page.locator('#ccg > .snap-btn').click()
        self.assertTrue(dl.value.suggested_filename.endswith('.png'))
        self.assertEqual(dialogs, [])  # no error alert
        self.assertEqual(errors, [])
        page.close()

    # ---------------------------------------------------------------- game cards (task 5.39)
    def test_cards_fit_390_and_nit_rows_follow_live_scores(self):
        page, errors = self.open(390, 'live')
        self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 390)
        for sec in ('bowls', 'nit', 'ccg'):
            over = page.evaluate(f"""[...document.querySelectorAll('#{sec} .bk-gc')].filter(c => c.scrollWidth > c.clientWidth + 1).length""")
            self.assertEqual(over, 0, sec)
        # live NIT groups: rows sorted by score; faded rows never past the bracket's eliminated look
        order = page.evaluate("""[...document.querySelectorAll('#nit .bk-gc[data-sort=score]:not([data-final])')].map(c =>
            [...c.querySelectorAll(':scope > .bk-row')].map(r => Number(r.querySelector('.bk-pt b').textContent)))""")
        self.assertTrue(order)
        for o in order:
            if all(x == x for x in o):
                self.assertEqual(o, sorted(o, reverse=True))
        ops = page.evaluate("[...document.querySelectorAll('.bk-gc .bk-row.lv-fade')].map(r => getComputedStyle(r).getPropertyValue('--lv-op'))")
        self.assertTrue(all(float(x) >= 0.35 - 1e-6 for x in ops), ops)
        self.assertEqual(errors, [])
        page.close()

    def test_bowl_tier_save_image(self):
        page, errors = self.open(390, 'live')
        dialogs = []
        page.on('dialog', lambda d: (dialogs.append(d.message), d.dismiss()))
        with page.expect_download(timeout=60000) as dl:
            page.locator('#bowls .bk-set .bk-setbtn').first.click()
        self.assertTrue(dl.value.suggested_filename.endswith('.png'))
        self.assertEqual(dialogs, [])
        self.assertEqual(errors, [])
        page.close()

    def test_past_season_cards_fit_390(self):
        page = self.browser.new_page(viewport={'width': 390, 'height': 1000})
        page.route('https://fonts.googleapis.com/**', lambda r: r.abort())
        page.route('https://fonts.gstatic.com/**', lambda r: r.abort())
        page.goto(f'http://127.0.0.1:{self.server.server_port}/reports/postseason-2025.html')
        self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 390)
        self.assertGreaterEqual(page.locator('#bowls .bk-gc .bk-row.lose').count(), 30)
        page.close()


if __name__ == '__main__':
    unittest.main()
