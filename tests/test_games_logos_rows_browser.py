"""Games page browser checks for tasks 5.44 (logo on the white tile) and 5.45 / 5.45.1 (Sleeper-style player cards).
Network-free (Sleeper / ESPN mocked, same fixture as test_scoreboard_browser.py).
RUN_SCOREBOARD_BROWSER_TESTS=1 python3 -m pytest -q tests/test_games_logos_rows_browser.py
"""
import copy
import hashlib
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
from pathlib import Path
import threading
import unittest
from urllib.parse import urlparse, parse_qs

ROOT = Path(__file__).resolve().parents[1]
GAME = 'scoreboard.html?league=1316899756005412864&week=6&roster=6'  # Stony Brook vs Montana State (Big Sky)
READY = "document.getElementById('updated')?.textContent.startsWith('Updated')"


def ev(i, state, teams, period=3):
    return {'id': i, 'date': '2026-10-20T00:15:00Z',
            'status': {'period': period, 'displayClock': '6:12', 'type': {'state': state, 'completed': state == 'post'}},
            'competitions': [{'competitors': [{'team': {'abbreviation': t}} for t in teams]}]}


def g(state, away, home, ascore=None, hscore=None, period=3, clock='8:09', date='2026-10-18T17:00:00Z'):
    """One ESPN game, two competitors (scores only once it has started)."""
    sc = state != 'pre'
    side = lambda ha, t, x: {'homeAway': ha, 'team': {'abbreviation': t}, **({'score': str(x)} if sc else {})}  # noqa: E731
    return {'id': f'{away}@{home}', 'date': date,
            'status': {'period': period if sc else 0, 'displayClock': clock if state == 'in' else '0:00',
                       'type': {'state': state, 'completed': state == 'post'}},
            'competitions': [{'competitors': [side('away', away, ascore), side('home', home, hscore)]}]}


# One live matchup with every phase. Live: GB@SF (Q4 8:09, 23-26), ATL@LV (Q3). Final: JAX@BUF 20-27, PIT@ARI.
# Not started: TB@CHI Sun 4:25 PM ET, DAL@NO, HOU@DEN. NYG (Zvada) and every unlisted team: bye.
# Injuries (mocked below): Purdy Q (live), Egbuka D (pre), Loveland O (pre), Tuten Q (final -> hidden).
MIXED = [g('in', 'GB', 'SF', 23, 26, 4, '8:09'), g('in', 'ATL', 'LV', 17, 9, 3, '11:28'),
         g('post', 'JAX', 'BUF', 20, 27, 4), g('post', 'PIT', 'ARI', 24, 21, 4),
         g('pre', 'TB', 'CHI', date='2026-10-18T20:25:00Z'), g('pre', 'DAL', 'NO'), g('pre', 'HOU', 'DEN', date='2026-10-18T20:05:00Z')]
PRE = [g('pre', e['competitions'][0]['competitors'][0]['team']['abbreviation'],
         e['competitions'][0]['competitors'][1]['team']['abbreviation']) for e in MIXED]
# Statuses the test depends on are all set here: the real players.json is refreshed on game days.
FINAL = [g('post', *[c['team']['abbreviation'] for c in e['competitions'][0]['competitors']], 23, 26, 4)
         for e in MIXED]
INJ = {'8183': 'Questionable', '12490': 'Questionable', '12514': 'Doubtful', '12517': 'Out', '12527': 'Active', '9509': 'Active',
       '11604': 'Active', '7588': 'Active'}
CARD = """n=>{const c=document.querySelector(`.board .card[title="${n}"]`);if(!c)return null;const q=x=>c.querySelector(x);
  const inj=q('.inj');return {score:q('.ps [aria-hidden]')?.textContent??q('.ps').textContent,muted:q('.ps').classList.contains('nd'),
  proj:q('.pj').textContent,projStyle:q('.pj').getAttribute('style')||'',pos:q('.cp > span').textContent,game:q('.cg').textContent,
  inj:inj?{letter:inj.querySelector('[aria-hidden]').textContent,title:inj.title,sr:inj.querySelector('.vh').textContent,color:getComputedStyle(inj).color}:null,
  dot:q('.cg .gdot')?getComputedStyle(q('.cg .gdot')).backgroundColor:null,mute:getComputedStyle(q('.cp')).color,
  right:c.classList.contains('r')};}"""


@unittest.skipUnless(os.environ.get('RUN_SCOREBOARD_BROWSER_TESTS') == '1', 'opt-in browser checks')
class GamesLogosRowsBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.fixture = json.loads((ROOT / 'tests/fixtures/scoreboard-week06.json').read_text())
        meta = json.loads((ROOT / 'data/scoreboard/2026/players.json').read_text())
        cls.all_teams = sorted({p['team'] for p in meta.values() if p['team']})
        cls.index = json.loads((ROOT / 'data/scoreboard/index.json').read_text())

        class Quiet(SimpleHTTPRequestHandler):
            def log_message(self, *a): pass
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, directory=str(ROOT)))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.pw = sync_playwright().start()
        args = {'headless': True, 'args': ['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu']}
        if os.environ.get('SCOREBOARD_BROWSER'):
            args['executable_path'] = os.environ['SCOREBOARD_BROWSER']
        cls.browser = cls.pw.chromium.launch(**args)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close(); cls.pw.stop(); cls.server.shutdown(); cls.server.server_close()

    def open(self, url, width=1440, phase='in', events=None, scheme='light', current=True):
        page = self.browser.new_page(viewport={'width': width, 'height': 1000}, service_workers='block', color_scheme=scheme)
        page.add_init_script("try{sessionStorage.setItem('ncaa180.push.snooze','1');localStorage.setItem('sb-bench-open','1')}catch(e){}")
        errors = []; page.on('pageerror', lambda e: errors.append(str(e)))
        rs = copy.deepcopy(self.fixture['rosters'])
        if phase == 'pre':
            for r in rs: r['points'] = 0; r['players_points'] = {p: 0 for p in r['players']}

        def api(route):
            u = route.request.url
            if '/matchups/' in u: d = rs
            elif '/stats/' in u: d = {} if phase == 'pre' else self.fixture['stats']
            elif u.endswith('/users'): d = [{'user_id': 'u' + str(r['roster_id']), 'display_name': 'Manager ' + str(r['roster_id'])} for r in rs]
            elif u.endswith('/rosters'): d = [{'roster_id': r['roster_id'], 'owner_id': 'u' + str(r['roster_id'])} for r in rs]
            else: d = {'scoring_settings': self.fixture['scoring']}
            route.fulfill(content_type='application/json', body=json.dumps(d))

        def espn(route):
            w = int(parse_qs(urlparse(route.request.url).query).get('week', ['6'])[0])
            e = events if events is not None else [ev('all', phase, self.all_teams, 4)]
            route.fulfill(content_type='application/json', body=json.dumps({'season': {'year': 2026}, 'week': {'number': w}, 'events': e}))
        if current:  # week 6 as the current week, so player statuses show (past weeks blank them)
            idx = copy.deepcopy(self.index); idx['week'] = 6
            meta = json.loads((ROOT / 'data/scoreboard/2026/players.json').read_text())
            for k, v in INJ.items(): meta[k] = {**meta[k], 'status': v}
            page.route('**/data/scoreboard/index.json', lambda r: r.fulfill(content_type='application/json', body=json.dumps(idx)))
            page.route('**/data/scoreboard/2026/players.json', lambda r: r.fulfill(content_type='application/json', body=json.dumps(meta)))
        page.route('https://api.sleeper.app/**', api)
        page.route('https://site.api.espn.com/**', espn)
        page.route('https://fonts.googleapis.com/**', lambda r: r.abort())
        page.route('https://fonts.gstatic.com/**', lambda r: r.abort())
        page.goto(f'http://127.0.0.1:{self.server.server_port}/reports/{url}')
        page.wait_for_function(READY)
        return page, errors

    def team(self, name):
        return next(t for l in self.index['leagues'].values() for t in l['teams'].values() if t['name'] == name)

    # ---- 5.44: the white tile gets the regular logo ------------------------------------------------------
    def icon_src(self, page, name):
        return page.evaluate("""n=>[...document.querySelectorAll('.score-row')].filter(r=>[...r.querySelector('.school')?.childNodes||[]].some(x=>x.nodeType===3&&x.textContent.trim()===n))
          .map(r=>r.querySelector('.team-icon img')?.getAttribute('src'))""", name)

    def test_544_nit_groups_dark_primary_alt_dark_teams_use_regular_logo(self):
        page, errors = self.open('scoreboard.html?week=13')
        for name, group in (('Oklahoma', 'Group I'), ('Air Force', 'Group J')):
            t = self.team(name)
            self.assertIn('/alt-dark/', t['logo_dark'], name)  # the conflict case: dark primary + white alt file
            card = page.locator(f'a.mini-match[aria-label$="{group}"]')
            self.assertEqual(card.count(), 1, group)
            src = card.locator('.score-row', has_text=name).locator('.team-icon img').get_attribute('src')
            self.assertEqual(src, t['logo'], name)
            bg = card.locator('.score-row', has_text=name).locator('.team-icon img').evaluate('i=>getComputedStyle(i).backgroundColor')
            self.assertEqual(bg, 'rgb(255, 255, 255)')  # the white tile stays
        srcs = page.evaluate("[...document.querySelectorAll('.team-icon img')].map(i=>i.getAttribute('src'))")
        self.assertTrue(srcs)
        self.assertEqual([s for s in srcs if '/alt-dark/' in s or '/glow-dark/' in s], [])
        self.assertEqual(errors, [])
        page.close()

    def test_544_regular_season_alt_dark_and_forced_teams_use_regular_logo(self):
        page, errors = self.open('scoreboard.html?week=6')
        for name in ('Oklahoma', 'Air Force', 'Tennessee'):  # Tennessee: logos.force (glow-dark) team
            t = self.team(name)
            got = self.icon_src(page, name)
            self.assertTrue(got, name)
            self.assertEqual(set(got), {t['logo']}, name)
        self.assertTrue(self.team('Tennessee')['logo_forced'])
        srcs = page.evaluate("[...document.querySelectorAll('.team-icon img')].map(i=>i.getAttribute('src'))")
        self.assertEqual([s for s in srcs if '/alt-dark/' in s or '/glow-dark/' in s], [])
        self.assertEqual(errors, [])
        page.close()

    # ---- 5.45 / 5.45.1: Sleeper-style player cards ------------------------------------------------------------
    def test_5451_live_matchup_cards(self):
        for width in (1440, 390, 320):
            for scheme in ('light', 'dark'):
                with self.subTest(width=width, scheme=scheme):
                    page, errors = self.open(GAME, width=width, events=MIXED, scheme=scheme)
                    self.assertNotIn('projected points', page.locator('.board h2').first.inner_text().lower())
                    # structure: every slot row = card | pill | card
                    shape = page.evaluate("[...document.querySelectorAll('.board-in>.prs>.pr')].map(r=>[...r.children].map(c=>c.classList.contains('card')?'card':c.classList.contains('sb')?'pill':'?').join(' '))")
                    self.assertTrue(shape); self.assertEqual(set(shape), {'card pill card'})
                    self.assertTrue(page.evaluate("""()=>[...document.querySelectorAll('.prs > .pr')].every(row=>{
                      const [left, badge, right] = [...row.children].map(el=>el.getBoundingClientRect());
                      return left.top===right.top && left.bottom===right.bottom &&
                        left.right<badge.left && badge.right<right.left && badge.width<=42;
                    })"""))
                    self.assertEqual(page.locator('.cn .inj').count(), 0)
                    self.assertGreater(page.locator('.cp .inj').count(), 0)
                    c = lambda n: page.evaluate(CARD, n)  # noqa: E731
                    purdy, love, jeanty, robinson = c('Brock Purdy'), c('Jordan Love'), c('Ashton Jeanty'), c('Bijan Robinson')
                    tuten, egbuka, zvada, loveland = c('Bhayshul Tuten'), c('Emeka Egbuka'), c('Dominic Zvada'), c('Colston Loveland')
                    self.assertTrue(all((purdy, love, jeanty, robinson, tuten, egbuka, zvada, loveland)))
                    # score position: "—" for pre and bye, 2-decimal for live and final
                    for p, who in ((egbuka, 'pre'), (zvada, 'bye'), (loveland, 'pre, out')):
                        self.assertEqual(p['score'], '—', who); self.assertTrue(p['muted'], who)
                        self.assertRegex(p['proj'], r'^projection \d+\.\d$', who)  # projection under the score
                    for p, who in ((purdy, 'live'), (tuten, 'final')):
                        self.assertRegex(p['score'], r'^\d+\.\d\d$', who); self.assertFalse(p['muted'], who)
                    # game line, each state
                    self.assertEqual(purdy['game'], 'Q4 08:09 · 26–23 vs GB')
                    self.assertEqual(love['game'], 'Q4 08:09 · 23–26 @ SF')
                    self.assertEqual(tuten['game'], 'Final · 20–27 @ BUF')
                    self.assertEqual(egbuka['game'], 'Sun 4:25 PM @ CHI')
                    self.assertEqual(zvada['game'], 'Bye')
                    self.assertEqual(purdy['pos'], 'QB · SF')
                    # grey live dot (the muted text colour), not red; none outside live games
                    self.assertEqual(purdy['dot'], purdy['mute']); self.assertIsNone(tuten['dot']); self.assertIsNone(egbuka['dot'])
                    # injury tags: letter + full word (title and screen-reader text); hidden once his game is final
                    for p, letter, word in ((purdy, 'Q', 'Questionable'), (egbuka, 'D', 'Doubtful'), (loveland, 'O', 'Out')):
                        self.assertEqual((p['inj']['letter'], p['inj']['title'], p['inj']['sr']), (letter, word, word))
                    self.assertIsNone(tuten['inj'])  # Questionable, game final
                    self.assertIsNone(jeanty['inj'])
                    self.assertEqual(len({purdy['inj']['color'], egbuka['inj']['color'], loveland['inj']['color']}), 3)
                    bad = page.evaluate("(()=>{const x=document.createElement('span');x.style.color='var(--bad)';document.querySelector('.board').append(x);const c=getComputedStyle(x).color;x.remove();return c})()")
                    self.assertEqual(loveland['inj']['color'], bad)  # Out = --bad
                    # live projection under the score, tinted by tracking vs pregame projection
                    self.assertRegex(jeanty['proj'], r'^live projection \d+\.\d$')
                    self.assertIn('var(--good)', jeanty['projStyle']); self.assertIn('var(--bad)', robinson['projStyle'])
                    # right side mirrored
                    self.assertFalse(purdy['right']); self.assertTrue(love['right'])
                    # no red per-player live tag any more
                    self.assertEqual(page.locator('.board .lv').count(), 0)
                    if width == 1440:
                        self.assertLessEqual(page.evaluate("document.querySelector('.board-in').getBoundingClientRect().width"), 760)
                    else:  # both cards side by side, nothing overflows the card
                        tops = page.evaluate("[...document.querySelectorAll('.board-in>.prs>.pr')].map(r=>[...r.querySelectorAll('.card')].map(c=>Math.round(c.getBoundingClientRect().top)))")
                        self.assertTrue(all(len(t) == 2 and t[0] == t[1] for t in tops), tops)
                        over = page.evaluate("[...document.querySelectorAll('.board .card')].filter(c=>c.scrollWidth>c.clientWidth+1).length")
                        self.assertEqual(over, 0)
                    self.assertFalse(page.evaluate('document.documentElement.scrollWidth > innerWidth'))
                    self.assertEqual(errors, [])
                    page.close()

    def test_5451_bench_uses_cards(self):
        page, errors = self.open(GAME, width=390, events=MIXED)
        n = page.evaluate("document.querySelectorAll('details.bench-d .prs>.pr').length")
        self.assertGreater(n, 0)
        self.assertEqual(page.evaluate("[...document.querySelectorAll('details.bench-d .prs>.pr')].filter(r=>r.querySelectorAll('.card').length!==2).length"), 0)
        self.assertEqual(errors, [])
        page.close()

    def test_5451_long_names_fit_at_320(self):
        # Long names can wrap on narrow phones while the opposing cards stay aligned.
        page, errors = self.open(GAME, width=320, events=MIXED)
        meta = json.loads((ROOT / 'data/scoreboard/2026/players.json').read_text())
        longest = sorted((v['name'] for v in meta.values() if v.get('team') and v['position'] in ('QB', 'RB', 'WR', 'TE', 'K')), key=len)[-1]
        page.evaluate("n=>{document.querySelectorAll('.board .card .cn').forEach(b=>b.textContent=n.replace(/^(\\S)\\S+\\s/,'$1. '))}", longest)
        self.assertFalse(page.evaluate('document.documentElement.scrollWidth > innerWidth'))
        self.assertEqual(page.evaluate("[...document.querySelectorAll('.board .card')].filter(c=>c.scrollWidth>c.clientWidth+1).length"), 0)
        self.assertTrue(page.evaluate("""()=>[...document.querySelectorAll('.prs > .pr')].every(row=>{
          const [left, , right] = [...row.children].map(el=>el.getBoundingClientRect());
          return left.top===right.top && left.bottom===right.bottom;
        })"""))
        self.assertEqual(errors, [])
        page.close()

    def test_5451_past_week_hides_injury_tags(self):
        page, errors = self.open(GAME, events=MIXED, current=False)  # week 6 < current week: statuses are blanked
        self.assertEqual(page.locator('.board .inj').count(), 0)
        self.assertEqual(errors, [])
        page.close()

    def test_545_pregame_view_keeps_projections(self):
        page, errors = self.open(GAME, phase='pre', events=PRE)
        self.assertIn('projected points', page.locator('.board h2').first.inner_text().lower())
        txt = page.evaluate("[...document.querySelectorAll('.board>.board-in>.prs .card .ps')].map(s=>s.textContent)")
        self.assertTrue(txt)
        self.assertEqual(page.locator('.board .ps.nd').count(), 0)
        self.assertTrue(any(re.fullmatch(r'\d+\.\d', t) for t in txt), txt)  # projections, 1 decimal
        self.assertIn('Sun ', page.locator('.board .card .cg').first.inner_text())
        self.assertEqual(errors, [])
        page.close()

    def test_scoreboard_page_versions_player_card_markup(self):
        script = (ROOT / 'reports/assets/scoreboard.js').read_bytes()
        version = hashlib.sha256(script).hexdigest()[:12]
        self.assertIn(f'src="assets/scoreboard.js?v={version}"', (ROOT / 'reports/scoreboard.html').read_text())

    def test_pair_series_exports_and_nit_group_has_no_series(self):
        page, errors = self.open(GAME, width=390, events=MIXED)
        line = page.locator('.series-line')
        line.wait_for(state='visible')
        self.assertIn('entering this game', line.inner_text())
        self.assertIn('last met', line.inner_text())
        link = line.get_by_role('link', name=re.compile('All-time history vs '))
        self.assertRegex(link.get_attribute('href'), r'team\.html\?league=.+&roster=.+&vs=.+#tm-h2h$')
        page.evaluate("""() => { const save = NCAASnap.save; NCAASnap.save = options => {
          const doc = new DOMParser().parseFromString(options.html, 'text/html');
          window.exportedSeries = doc.querySelector('.series-line')?.textContent;
          return save(options);
        }; }""")
        with page.expect_download(timeout=30000) as dl:
            page.click('#save-img')
        self.assertEqual(Path(dl.value.path()).read_bytes()[:8], b'\x89PNG\r\n\x1a\n')
        self.assertEqual(page.evaluate('window.exportedSeries'), line.text_content())
        self.assertEqual(errors, [])
        page.close()

        page, errors = self.open('scoreboard.html?week=13&post=2026-NIT-GS1-A', width=390, events=MIXED)
        self.assertEqual(page.locator('.gr').count(), 4)
        self.assertEqual(page.locator('.series-line').count(), 0)
        self.assertEqual(errors, [])
        page.close()

    def test_save_image_renders_mirrored_cards(self):
        from PIL import Image, ImageChops

        def color_mask(img, rgb):
            diff = ImageChops.difference(img, Image.new('RGB', img.size, rgb))
            r, g, b = diff.split()
            return ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda n: 255 if n <= 1 else 0)

        for phase, width, events in (('pre', 320, PRE), ('in', 390, MIXED), ('post', 1440, FINAL)):
            for scheme in ('light', 'dark'):
                with self.subTest(phase=phase, width=width, scheme=scheme):
                    page, errors = self.open(GAME, width=width, phase=phase, events=events, scheme=scheme)
                    page.emulate_media(reduced_motion='reduce')
                    page.locator('.bench-d').evaluate('d=>d.open=false')
                    with page.expect_download(timeout=30000) as dl:
                        page.click('#save-img')
                    with Image.open(dl.value.path()) as output:
                        self.assertEqual(output.format, 'PNG')
                        img = output.convert('RGB')
                    self.assertEqual(img.width, 800)  # fixed 400 CSS px frame at 2x
                    badge = color_mask(img, (244, 166, 182)).getbbox()
                    self.assertIsNotNone(badge)
                    x0, y0, x1, y1 = badge
                    self.assertLessEqual(x1 - x0, 84)  # QB stays compact in the exported pixels
                    self.assertAlmostEqual((x0 + x1) / 2, img.width / 2, delta=3)
                    card, ink, mute, injury = (
                        ((37, 47, 71), (232, 237, 246), (154, 167, 189), (242, 201, 76)) if scheme == 'dark'
                        else ((243, 244, 245), (20, 33, 58), (93, 106, 128), (125, 90, 0))
                    )
                    # Both rendered card backgrounds flank the badge at the same height.
                    line = (42, 55, 86) if scheme == 'dark' else (213, 219, 229)
                    panel = (22, 33, 58) if scheme == 'dark' else (255, 255, 255)
                    fill = tuple(round(a * .55 + b * .45) for a, b in zip(card, panel)) if phase == 'in' else card
                    bounds = [color_mask(img.crop((x - 5, y0 - 18, x + 5, y0 + 78)), fill).getbbox()
                              for x in (260, 540)]
                    self.assertTrue(all(bounds), bounds)
                    for edge in (1, 3):
                        self.assertAlmostEqual(bounds[0][edge], bounds[1][edge], delta=2)
                    self.assertGreater(bounds[0][3] - bounds[0][1], 72)
                    if phase == 'in':
                        self.assertIsNone(color_mask(img.crop((255, y0 - 10, 265, y0 + 70)), card).getbbox())
                    # Around the first badge, verify names at the outer edges, projections
                    # near the center under their scores, and a lower NFL info line on both sides.
                    for left, right in ((50, 230), (570, 750)):
                        self.assertIsNotNone(color_mask(img.crop((left, y0 - 16, right, y0 + 18)), ink).getbbox())
                        self.assertIsNotNone(color_mask(img.crop((left, y0 + 44, right, y0 + 67)), mute).getbbox())
                    projection = color_mask(img.crop((302, y0 + 16, x0 - 10, y0 + 44)), mute).getbbox()
                    if phase == 'pre':
                        self.assertIsNone(projection)
                    else:
                        self.assertIsNotNone(projection)
                    injury_tag = color_mask(img.crop((50, y0 + 16, 230, y0 + 44)), injury).getbbox()
                    self.assertEqual(injury_tag is not None, phase != 'post')
                    # The noteworthy bench is drawn even though its disclosure was closed.
                    footer_start = img.height - 92
                    bench = color_mask(img.crop((x0 + 4, footer_start - 350, x1 - 4, footer_start)), line).getbbox()
                    self.assertIsNotNone(bench)
                    self.assertEqual(errors, [])
                    page.close()


if __name__ == '__main__':
    unittest.main()
