"""Games overview Save image (task 5.48): a button in every collapsible section header and on every game card,
drawn by the shared NCAASnap (assets/snapshot.js) with the site labels. Network-free (Sleeper / ESPN mocked).
RUN_SCOREBOARD_BROWSER_TESTS=1 python3 -m pytest -q tests/test_games_snap_browser.py
"""
import copy
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
import unittest
from urllib.parse import urlparse, parse_qs

ROOT = Path(__file__).resolve().parents[1]
READY = "document.getElementById('updated')?.textContent.startsWith('Updated')"
# Record every NCAASnap.save call (the real one still runs and downloads the PNG).
SPY = """window.__snaps=[];addEventListener('DOMContentLoaded',()=>{const S=window.NCAASnap;if(!S)return;const o=S.save;
  S.save=a=>{window.__snaps.push({...a,stamp:a.stamp&&{state:a.stamp.state,time:!!a.stamp.time},
    at:a.stamp?.time?a.stamp.time.getTime():null,note:a.stamp?.note||null});return o(a);};});"""
# Every disclosure on the board, whatever its class (the NIT group-leaders list was missed by a class list once).
SECTIONS = "#gotw-slot details, #board details"


@unittest.skipUnless(os.environ.get('RUN_SCOREBOARD_BROWSER_TESTS') == '1', 'opt-in browser checks')
class GamesSnapBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.fixture = json.loads((ROOT / 'tests/fixtures/scoreboard-week06.json').read_text())
        cls.index = json.loads((ROOT / 'data/scoreboard/index.json').read_text())
        meta = json.loads((ROOT / 'data/scoreboard/2026/players.json').read_text())
        cls.teams = sorted({p['team'] for p in meta.values() if p['team']})
        cls.pac = next(l['label'] for l in cls.index['leagues'].values() if 'PAC' in l['name'].upper())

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

    def open(self, week, state='in', follow=False, folded=(), width=400, fail=None):
        page = self.browser.new_page(viewport={'width': width, 'height': 1200}, service_workers='block', accept_downloads=True)
        push = {'follows': [{'kind': 'league', 'key': 'ncaa180|' + self.pac}]} if follow else {}
        page.add_init_script("try{sessionStorage.setItem('ncaa180.push.snooze','1');localStorage.setItem('ncaa180.push',%s);"
                             "localStorage.setItem('sb-folded',%s)}catch(e){}" % (json.dumps(json.dumps(push)), json.dumps(json.dumps(list(folded)))))
        page.add_init_script(SPY)
        errors = []; page.on('pageerror', lambda e: errors.append(str(e)))

        def api(route):
            u = route.request.url
            if fail and fail['on'] and f"/league/{fail['league']}/matchups/" in u:
                return route.fulfill(status=429, body='rate limited')
            if '/matchups/' in u:
                d = copy.deepcopy(self.fixture['rosters'])
                if state == 'pre':
                    for r in d: r['points'] = 0; r['players_points'] = {p: 0 for p in r['players']}
            elif '/stats/' in u: d = {} if state == 'pre' else self.fixture['stats']
            else: d = {'scoring_settings': self.fixture['scoring']}
            route.fulfill(content_type='application/json', body=json.dumps(d))

        def espn(route):
            w = int(parse_qs(urlparse(route.request.url).query)['week'][0])
            e = {'id': 'x', 'date': '2026-12-06T18:00:00Z', 'status': {'period': 4 if state == 'post' else 3, 'displayClock': '6:12',
                 'type': {'state': state, 'completed': state == 'post'}}, 'competitions': [{'competitors': [{'team': {'abbreviation': t}} for t in self.teams]}]}
            route.fulfill(content_type='application/json', body=json.dumps({'season': {'year': 2026}, 'week': {'number': w}, 'events': [e]}))
        idx = copy.deepcopy(self.index); idx['week'] = week
        page.route('**/data/scoreboard/index.json', lambda r: r.fulfill(content_type='application/json', body=json.dumps(idx)))
        page.route('https://api.sleeper.app/**', api)
        page.route('https://site.api.espn.com/**', espn)
        page.route('https://fonts.googleapis.com/**', lambda r: r.abort())
        page.route('https://fonts.gstatic.com/**', lambda r: r.abort())
        page.goto(f'http://127.0.0.1:{self.server.server_port}/reports/scoreboard.html?season=2026&week={week}')
        page.wait_for_function(READY, timeout=60000)
        return page, errors

    def coverage(self, page):
        return page.evaluate("""s=>({sections:[...document.querySelectorAll(s)].map(d=>({id:d.dataset.id||d.id,open:d.open,
            btn:d.querySelector(':scope>summary>.snap-btn')?.getAttribute('aria-label')||null,
            visible:!!d.querySelector(':scope>summary>.snap-btn')?.getBoundingClientRect().width})),
          cards:[...document.querySelectorAll('#board .mm, #gotw-slot .mm')].map(c=>c.querySelector(':scope>.snap-btn')?.getAttribute('aria-label')||null),
          anchorsUnwrapped:document.querySelectorAll('a.mini-match:not(.mm>a)').length,
          nested:document.querySelectorAll('a.mini-match button').length})""", SECTIONS)

    def save(self, page, locator):
        n = page.evaluate('window.__snaps.length')
        with page.expect_download(timeout=60000) as dl:
            locator.click()
        path = dl.value.path()
        png = Path(path).read_bytes()
        self.assertEqual(png[:8], b'\x89PNG\r\n\x1a\n')
        self.assertGreater(len(png), 2000)
        calls = page.evaluate('window.__snaps')
        self.assertEqual(len(calls), n + 1)
        return calls[-1], dl.value.suggested_filename

    def test_buttons_on_every_section_and_card(self):
        for week, follow in ((6, False), (13, True)):
            with self.subTest(week=week):
                page, errors = self.open(week, state='pre', follow=follow, folded=['post-Bowl'])
                c = self.coverage(page)
                self.assertTrue(c['sections'])
                self.assertEqual([s['id'] for s in c['sections'] if not s['btn'] or not s['visible']], [])
                self.assertTrue(all(s['btn'].startswith('Save image: ') for s in c['sections']))
                self.assertGreater(len(c['cards']), 10)
                self.assertNotIn(None, c['cards'])
                self.assertEqual((c['anchorsUnwrapped'], c['nested']), (0, 0))  # no <button> inside a card link
                if week == 13:
                    names = [s['btn'] for s in c['sections']]
                    self.assertIn(f'Save image: {self.pac} in the postseason', names)
                    self.assertIn('Save image: Playoff', names)
                    self.assertIn('Save image: NIT group leaders', names)  # lucky dog race disclosure ("winners" once final)
                    self.assertIn('Save image: Southern Miss vs Colorado', c['cards'])
                    bowl = next(s for s in c['sections'] if s['id'] == 'post-Bowl')
                    self.assertFalse(bowl['open']); self.assertTrue(bowl['visible'])  # collapsed: button still shown
                else:
                    self.assertIn('Save image: Big Sky', [s['btn'] for s in c['sections']])
                self.assertEqual(errors, [])
                page.close()

    def test_conference_section_png_live_stamp(self):
        page, errors = self.open(13, state='in', follow=True)
        sec = page.locator("details[data-id^='fol-lg-']").first
        n_cards = sec.locator('.mm').count()
        was_open = sec.evaluate('d=>d.open')  # followed-conference sections start collapsed
        self.assertEqual(n_cards, 11)  # Pac-12: 11 postseason games
        call, name = self.save(page, sec.locator(':scope>summary>.snap-btn'))
        self.assertEqual(call['stamp'], {'state': 'live', 'time': True})
        self.assertTrue(call['split'])
        self.assertEqual((call['width'], call['scale']), (400, 2))
        self.assertTrue(name.startswith(f'{self.pac}-in-the-postseason'), name)
        frag = page.evaluate("h=>{const d=document.createElement('div');d.innerHTML=h;const s=d.querySelector('details');return {open:s.open,cards:d.querySelectorAll('.mm').length}}", call['html'])
        self.assertEqual(frag, {'open': True, 'cards': 11})
        self.assertEqual(sec.evaluate('d=>d.open'), was_open)  # the button does not toggle the section
        self.assertEqual(errors, [])
        page.close()

    def test_game_card_png_is_that_card_only(self):
        page, errors = self.open(13, state='in', follow=True, folded=[f'fol-lg-{self.pac}'])  # fol-lg: stored = open
        sec = page.locator("details[data-id^='fol-lg-']").first
        card = sec.locator('.mm', has=page.locator('a[aria-label^="Southern Miss versus Colorado"]'))
        call, _ = self.save(page, card.locator(':scope>.snap-btn'))
        frag = page.evaluate("""h=>{const d=document.createElement('div');d.innerHTML=h;
            return {cards:d.querySelectorAll('.mm').length,key:d.querySelector('.mm').dataset.snap,title:d.querySelector('.snap-title').textContent}}""", call['html'])
        self.assertEqual(frag['cards'], 1)
        self.assertEqual(frag['key'], card.get_attribute('data-snap'))
        self.assertEqual(frag['title'], f'{self.pac} · First Round')
        self.assertEqual(call['stamp'], {'state': 'live', 'time': True})
        # NIT group card
        grp = page.locator("details[data-id='post-NIT'] .mm", has=page.locator('.grp')).first
        call, _ = self.save(page, grp.locator(':scope>.snap-btn'))
        self.assertRegex(call['title'], r'^NIT · .+ · Group [A-Z]+$')
        self.assertEqual(page.evaluate("h=>{const d=document.createElement('div');d.innerHTML=h;return d.querySelectorAll('.mm .grp').length}", call['html']), 1)
        self.assertEqual(errors, [])
        page.close()

    def test_group_leaders_png(self):
        page, errors = self.open(13, state='post', follow=True)
        d = page.locator('details.leaders')
        self.assertEqual(d.count(), 1)
        call, _ = self.save(page, d.locator(':scope>summary>.snap-btn'))
        self.assertTrue(call['title'].startswith('NIT group winners · '))
        frag = page.evaluate("h=>{const x=document.createElement('div');x.innerHTML=h;const s=x.querySelector('details.leaders');return {open:s.open,rows:s.querySelectorAll('li').length}}", call['html'])
        self.assertTrue(frag['open']); self.assertGreater(frag['rows'], 1)
        self.assertEqual(call['stamp'], {'state': 'final', 'time': False})
        self.assertEqual(errors, [])
        page.close()

    def test_card_button_never_covers_card_text(self):
        hits = """()=>[...document.querySelectorAll('.mm')].filter(m=>{const b=m.querySelector(':scope>.snap-btn').getBoundingClientRect();
          return [...m.querySelectorAll('.ptitle,.hdr3>span,.score-row>span,.ew')].some(e=>{const t=document.createRange();t.selectNodeContents(e);
            return [...t.getClientRects()].some(r=>r.width&&!(r.right<=b.left||r.left>=b.right||r.bottom<=b.top||r.top>=b.bottom));});}).map(m=>m.dataset.snap)"""
        for week, follow in ((13, True), (6, False)):
            for width in (320, 400, 1300):
                with self.subTest(week=week, width=width):
                    page, errors = self.open(week, state='in', follow=follow, folded=[f'fol-lg-{self.pac}'], width=width)
                    page.evaluate("document.querySelectorAll('details').forEach(d=>d.open=true)")
                    self.assertGreater(page.locator('.mm').count(), 10)
                    self.assertEqual(page.evaluate(hits), [])
                    self.assertEqual(errors, [])
                    page.close()

    def test_stale_conference_keeps_its_last_good_time(self):
        import time
        pac_id = next(i for i, l in self.index['leagues'].items() if l['label'] == self.pac)
        fail = {'league': pac_id, 'on': False}
        page, errors = self.open(13, state='in', follow=True, folded=[f'fol-lg-{self.pac}'], fail=fail)
        time.sleep(1.2)
        before = page.evaluate('Date.now()')
        fail['on'] = True  # the Pac-12 refresh returns HTTP 429; every other conference refreshes
        page.click('#refresh')
        page.wait_for_function("document.getElementById('updated').textContent.includes('conferences refreshed')", timeout=60000)
        sec = page.locator("details[data-id^='fol-lg-']").first
        self.assertIn('STALE', page.locator('#board').inner_text())
        stale, _ = self.save(page, sec.locator('.mm', has=page.locator('a[aria-label^="Southern Miss versus Colorado"]')).locator(':scope>.snap-btn'))
        self.assertLess(stale['at'], before)  # Pac-12's last good load, not the newer refresh
        self.assertEqual(stale['note'], 'some scores could not refresh')
        pac_names = [t['name'] for t in self.index['leagues'][pac_id]['teams'].values()]
        i = page.evaluate("""n=>[...document.querySelectorAll("details[data-id='post-Playoff'] .mm")].findIndex(m=>{
            const l=m.querySelector('a').getAttribute('aria-label');return !n.some(x=>l.startsWith(x+' versus')||l.includes(' versus '+x+' —'));})""", pac_names)
        self.assertGreaterEqual(i, 0)
        fresh, _ = self.save(page, page.locator("details[data-id='post-Playoff'] .mm").nth(i).locator(':scope>.snap-btn'))
        self.assertGreaterEqual(fresh['at'], before)  # no Pac-12 team: the new refresh time
        self.assertIsNone(fresh['note'])
        sec_call, _ = self.save(page, sec.locator(':scope>summary>.snap-btn'))
        self.assertLess(sec_call['at'], before)
        page.close()

    def test_pregame_and_final_labels_and_keyboard(self):
        for state, want in (('pre', {'state': 'pregame', 'time': False}), ('post', {'state': 'final', 'time': False})):
            with self.subTest(state=state):
                page, errors = self.open(6, state=state)
                conf = page.locator('#board details.conference').first
                btn = conf.locator(':scope>summary>.snap-btn')
                btn.focus()
                self.assertEqual(page.evaluate('document.activeElement.classList.contains("snap-btn")'), True)
                n = page.evaluate('window.__snaps.length')
                with page.expect_download(timeout=60000):
                    page.keyboard.press('Enter')
                self.assertTrue(conf.evaluate('d=>d.open'))  # Enter saves, does not fold
                self.assertEqual(page.evaluate('window.__snaps.length'), n + 1)
                self.assertEqual(page.evaluate('window.__snaps.at(-1).stamp'), want)
                call, _ = self.save(page, conf.locator('.mm>.snap-btn').first)
                self.assertEqual(call['stamp'], want)
                self.assertRegex(call['title'], r' · Week 6$')
                self.assertEqual(errors, [])
                page.close()


if __name__ == '__main__':
    unittest.main()
