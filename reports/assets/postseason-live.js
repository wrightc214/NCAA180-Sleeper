/* Postseason page live layer (task 5.40, CW 2026-12-03).
 * Fills this week's Bracket / Bowls / NIT games in the browser; never writes to the repo.
 *  - before a game's first starter plays: Tuesday projection (frozen week file), labelled PROJ
 *  - live: points (standard = Sleeper now) with the live projection under it, LIVE tag
 *  - every starter done but not settled: points + "Unofficial"; settled games are left to the page
 * Fading (CW): strength = live chance / the game's leading live chance (50/50 = both full colour),
 * blended toward the page's eliminated look, never past it. Live chance = the Games page model
 * (ScoreboardOverview.summarize), so time remaining is built in. */
// Pure model (also loaded by tests/postseason-live.test.js).
(function (root, factory) {
  const M = factory();
  if (typeof module === 'object' && module.exports) module.exports = M; else root.PostseasonLiveModel = M;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  // Strength 0..1 per side = chance / leading chance (CW: 50/50 = both full colour). null = no fade.
  function strengths(chances) {
    if (!Array.isArray(chances) || chances.some(c => c === null || c === undefined || !Number.isFinite(Number(c)))) return chances ? chances.map(() => null) : null;
    const lead = Math.max(...chances.map(Number));
    return chances.map(c => (lead > 0 ? Math.max(0, Math.min(1, Number(c) / lead)) : null));
  }
  // CSS for a strength: blend toward the eliminated look [opacity, grayscale]; never past it.
  function fade(k, dim) {
    if (k === null || k === undefined || k >= 0.999) return null;
    const [D, G] = dim, x = Math.max(0, Math.min(1, k));
    return {opacity: 1 - (1 - D) * (1 - x), gray: G * (1 - x)};
  }
  // One game's display from the Games page model summary (ScoreboardOverview.summarize).
  function view(keys, s, proj) {
    if (!s.started) return {state: 'pre', sides: Object.fromEntries(keys.map((k, i) => [k, {top: Number(proj[i]).toFixed(1), bottom: 'PROJ', strength: null}]))};
    const act = s.models.map(m => m.actual);
    let chance = null, state = 'live';
    if (s.final) { state = 'done'; const top = Math.max(...act); chance = act.map(a => (a === top ? 100 : 0)); }
    else if (s.group) chance = s.chances;
    else if (s.probability !== null && s.probability !== undefined) chance = [s.probability, 100 - s.probability];
    const st = strengths(chance), best = Math.max(...act);
    return {state, sides: Object.fromEntries(keys.map((k, i) => [k, {
      top: act[i].toFixed(2), bottom: state === 'live' ? `PROJ ${Number(s.proj[i]).toFixed(1)}` : '',
      strength: st ? st[i] : null, lead: !!s.group && state === 'live' && act[i] === best}]))};
  }
  // Game cards (task 5.39): a faded row keeps full opacity; its colour greys and the text falls back to
  // black/white under 4.5:1 (bracket.readable, CW's standing colour rule).
  function lum(h) {
    return [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255)
      .map(c => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
      .reduce((a, c, i) => a + c * [0.2126, 0.7152, 0.0722][i], 0);
  }
  function contrast(a, b) { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); }
  function readable(bg, fg) {
    if (!/^#[\da-f]{6}$/i.test(bg || '') || !/^#[\da-f]{6}$/i.test(fg || '')) return fg;
    if (contrast(bg, fg) >= 4.5) return fg;
    return contrast(bg, '#000000') >= contrast(bg, '#ffffff') ? '#000000' : '#ffffff';
  }
  return {strengths, fade, view, contrast, readable};
});

(async function () {
  'use strict';
  if (typeof document === 'undefined') return;
  const M = window.PostseasonLiveModel;
  const wrap = document.querySelector('.wrap[data-live-season]');
  const C = window.ScoreboardCore, S = window.ScoreboardOverview;
  if (!wrap || !C || !S) return;
  const season = Number(wrap.dataset.liveSeason);
  const ET = t => t.toLocaleString('en-US', {timeZone: 'America/New_York', hour: 'numeric', minute: '2-digit'}) + ' ET';
  async function get(url, ms = 20000) {
    const ac = new AbortController(), t = setTimeout(() => ac.abort(), ms);
    try { const r = await fetch(url, {signal: ac.signal, cache: 'no-cache'}); if (!r.ok) throw Error(`HTTP ${r.status}`); return await r.json(); }
    finally { clearTimeout(t); }
  }

  let cfg, index, baseline, metadata;
  try {
    cfg = await get('../config/league.json');
    index = await get(`${cfg.data.scoreboard}/index.json`);
  } catch (e) { return; }
  const week = Number(index.week);
  if (Number(index.season) !== season || week < Number(cfg.schedule.postseason_start_week)) return;
  try { baseline = await get(`${cfg.data.scoreboard}/${season}/week-${String(week).padStart(2, '0')}.json`); } catch (e) { return; }
  if (baseline.event !== 'postseason' || !Array.isArray(baseline.games)) return;

  const templates = [...document.querySelectorAll('template')];
  const find = sel => [...document.querySelectorAll(sel), ...templates.flatMap(t => [...t.content.querySelectorAll(sel)])];
  const settled = el => el.hasAttribute('data-final') || el.classList.contains('st-final');
  // Only games on this page, this week, not yet settled.
  const shown = baseline.games.filter(g => { const els = find(`[data-gid="${CSS.escape(g.id)}"]`); return els.length && !els.every(settled); });
  if (!shown.length) return;

  const disp = cfg.postseason?.display || {}, bcfg = disp.bracket || {};
  const DIM = {bk: [Number(bcfg.loser_opacity ?? 0.35), Number(bcfg.loser_grayscale ?? 0.6)], row: [0.55, 0], card: [1, 1]};
  const REFRESH = Number(disp.live_refresh_ms || 60000);
  const key = (lid, rid) => `${lid}|${rid}`;

  // status line under the page title
  const status = document.createElement('p');
  status.className = 'lv-status';
  status.setAttribute('role', 'status');
  status.style.cssText = 'margin:-4px 0 14px;font-size:12px;color:var(--mute)';
  wrap.querySelector('header')?.after(status);

  // ---------- colour helpers (eliminated look for exports: CSS filter can't be drawn by html2canvas)
  const hex = v => { const m = String(v || '').match(/#([\da-f]{6})\b/i); return m ? '#' + m[1].toLowerCase() : null; };
  function grayMix(h, g) {
    if (!h) return h;
    const [r, gg, b] = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16)), a = 1 - g;
    const out = [[0.2126 + 0.7874 * a, 0.7152 - 0.7152 * a, 0.0722 - 0.0722 * a],
      [0.2126 - 0.2126 * a, 0.7152 + 0.2848 * a, 0.0722 - 0.0722 * a],
      [0.2126 - 0.2126 * a, 0.7152 - 0.7152 * a, 0.0722 + 0.9278 * a]]
      .map(m => Math.max(0, Math.min(255, Math.round(m[0] * r + m[1] * gg + m[2] * b))));
    return '#' + out.map(v => v.toString(16).padStart(2, '0')).join('');
  }

  // ---------- painting
  function paintRow(row, top, bottom, pre, strength) {
    const pts = row.querySelector('.bk-pt, .pts');
    if (pts) {
      const b = pts.querySelector('b') || pts, sm = pts.querySelector('small');
      b.textContent = top; if (sm) sm.textContent = bottom;
      pts.classList.toggle('lv-pre', !!pre);
    }
    const bk = row.classList.contains('bk-row'), [D, G] = DIM[row.closest('.bk-gc') ? 'card' : bk ? 'bk' : 'row'];
    if (strength === null || strength >= 0.999) {
      row.classList.remove('lv-fade');
      row.style.removeProperty('--lv-op'); row.style.removeProperty('--lv-gray');
      delete row.dataset.lvg;
      if (bk && row.dataset.lvBg) { row.style.background = row.dataset.lvBg; row.style.color = row.dataset.lvFg; delete row.dataset.xbg; delete row.dataset.xfg; }
      return;
    }
    const f = M.fade(strength, [D, G]), op = f.opacity, gray = f.gray;
    row.classList.add('lv-fade');
    row.style.setProperty('--lv-op', op.toFixed(3)); row.style.setProperty('--lv-gray', gray.toFixed(3));
    if (bk) {  // export colours (bracket.js forImage) for this grey level
      if (!row.dataset.lvBg) {
        const st = row.getAttribute('style') || '';
        row.dataset.lvBg = hex((st.match(/background:\s*([^;]+)/) || [])[1]) || '';
        row.dataset.lvFg = hex((st.match(/(?:^|;)\s*color:\s*([^;]+)/) || [])[1]) || '';
      }
      row.dataset.lvg = gray.toFixed(3);
      if (row.dataset.lvBg) { row.dataset.xbg = grayMix(row.dataset.lvBg, gray); row.dataset.xfg = grayMix(row.dataset.lvFg, gray); }
      if (row.closest('.bk-gc') && row.dataset.xbg) {  // game card: greyed colours, readable text, no fading
        row.dataset.xfg = M.readable(row.dataset.xbg, row.dataset.xfg);
        row.style.background = row.dataset.xbg; row.style.color = row.dataset.xfg;
      }
    }
  }
  function paintGame(g, view) {
    for (const el of find(`[data-gid="${CSS.escape(g.id)}"]`)) {
      if (settled(el)) continue;
      el.classList.toggle('st-live', view.state === 'live');
      if (el.classList.contains('st-upcoming') && view.state !== 'pre') el.classList.remove('st-upcoming');
      if (view.state === 'pre' && !el.classList.contains('st-upcoming') && el.matches('.bk-g, .bk-card')) el.classList.add('st-upcoming');
      // LIVE tag: desktop bracket box / phone card footer / list card status line
      const tagHost = el.matches('.bk-g') ? el : el.querySelector('.bk-fs');
      let tag = tagHost?.querySelector(':scope > .bk-live');
      if (view.state === 'live' && tagHost && !tag) { tag = document.createElement('span'); tag.className = 'bk-live'; tag.setAttribute('aria-label', 'Live'); tag.textContent = 'LIVE'; tagHost.prepend(tag); }
      if (view.state !== 'live' && tag) tag.remove();
      const fs = el.querySelector('.bk-fs'), label = view.state === 'pre' ? 'Upcoming' : view.state === 'done' ? `Unofficial · ${ET(view.time || new Date())}` : '';
      if (fs) { [...fs.childNodes].filter(n => n.nodeType === 3).forEach(n => n.remove()); fs.append(document.createTextNode(label)); }
      const pend = el.querySelector(':scope > .pending');
      if (pend) { pend.textContent = view.state === 'live' ? 'Live · unofficial' : label; pend.classList.toggle('lv-live', view.state === 'live'); }
      for (const row of el.querySelectorAll('[data-side]')) {
        const s = view.sides[row.dataset.side];
        if (!s) continue;
        paintRow(row, s.top, s.bottom, view.state === 'pre', s.strength);
        row.classList.toggle('lv-lead', !!s.lead);
      }
      // NIT group cards: rows by score once the games start (pregame keeps the draw order)
      if (el.dataset.sort === 'score' && view.state !== 'pre') {
        const rows = [...el.querySelectorAll(':scope > [data-side]')];
        const val = r => Number(view.sides[r.dataset.side]?.top ?? -Infinity);
        const head = rows[0]?.previousElementSibling;
        if (head) head.after(...rows.slice().sort((a, b) => val(b) - val(a)));
      }
    }
  }

  // ---------- pregame view straight from the frozen week (no live data needed)
  const pregame = g => M.view(g.sides.map(x => key(x.LeagueID, x.RosterID)), {started: false}, g.sides.map(x => x.Proj));
  shown.forEach(g => paintGame(g, pregame(g)));
  let views = new Map(shown.map(g => [g.id, pregame(g)]));

  // ---------- live
  function nflGames(data) {
    if (Number(data.season?.year) !== season || Number(data.week?.number) !== week || !data.events?.length) throw Error('NFL schedule does not match this week');
    const out = {};
    for (const ev of data.events) {
      const st = ev.status || {}, type = st.type || {};
      const game = {state: type.state, period: Number(st.period || 0), clock: st.displayClock || '', kickoff: ev.date, id: ev.id};
      if (type.state === 'post' && !type.completed) game.state = 'unknown';
      for (const comp of ev.competitions || []) for (const side of comp.competitors || []) {
        const a = side.team?.abbreviation; out[({WSH: 'WAS', LA: 'LAR', JAC: 'JAX'})[a] || a] = game;
      }
    }
    return out;
  }
  const settings = new Map();
  let timer = null, busy = false, failures = 0, lastOk = null;

  function viewFor(g, s, now) {
    return {...M.view(g.sides.map(x => key(x.LeagueID, x.RosterID)), s, g.sides.map(x => x.Proj)), time: now};
  }

  function stampState() {
    const st = [...views.values()].map(v => v.state);
    return st.includes('live') ? 'live' : st.includes('done') ? 'final' : 'pregame';
  }
  function setStamps(now) {
    const state = stampState();
    for (const bk of document.querySelectorAll('.bk')) { bk.dataset.lvState = state; bk.dataset.lvTime = String(now.getTime()); }
    wrap.dataset.lvState = state; wrap.dataset.lvTime = String(now.getTime());
  }
  // Section "save image" (bowl_projection.snap_js) asks here for the label of a section's games.
  window.NCAALiveStamp = sec => {
    const ids = new Set([...sec.querySelectorAll('[data-gid]')].map(e => e.dataset.gid));
    const st = [...views.entries()].filter(([id]) => ids.has(id)).map(([, v]) => v.state);
    if (!st.length || !lastOk) return null;
    return {state: st.includes('live') ? 'live' : st.includes('done') ? 'final' : 'pregame', time: lastOk};
  };

  function schedule(ms) { clearTimeout(timer); timer = document.hidden ? null : setTimeout(refresh, ms); }
  async function refresh() {
    if (busy || document.hidden) return;
    busy = true;
    try {
      const lids = [...new Set(shown.flatMap(g => g.sides.map(x => String(x.LeagueID))))];
      const [clock, feed] = await Promise.all([
        get(`${cfg.api.espn}?dates=${season}&week=${week}&seasontype=2`),
        get(`${cfg.api.sleeper}/stats/nfl/regular/${season}/${week}`)]);
      const nfl = nflGames(clock), stats = C.statsMap(feed);
      if (!metadata) metadata = await get(`${cfg.data.scoreboard}/${season}/players.json`);
      const per = new Map();
      await Promise.all(lids.map(async lid => {
        const [rs, league] = await Promise.all([get(`${cfg.api.sleeper}/league/${lid}/matchups/${week}`),
          settings.get(lid) || get(`${cfg.api.sleeper}/league/${lid}`)]);
        settings.set(lid, league);
        per.set(lid, {rs, scoring: league.scoring_settings});
      }));
      const now = new Date(), next = new Map();
      for (const g of shown) {
        const parts = g.sides.map(x => { const c = per.get(String(x.LeagueID)), r = c?.rs?.find(r => String(r.roster_id) === String(x.RosterID));
          return r ? {r: {...r, leagueId: String(x.LeagueID)}, sc: c.scoring} : null; });
        if (parts.some(p => !p)) { next.set(g.id, views.get(g.id)); continue; }
        const s = S.summarize(parts.map(p => p.r), metadata, baseline, nfl, stats, parts.map(p => p.sc), cfg, false);
        const v = viewFor(g, s, now);
        next.set(g.id, v); paintGame(g, v);
      }
      views = next; lastOk = now; failures = 0;
      setStamps(now);
      const st = [...views.values()].map(v => v.state);
      const live = st.includes('live');
      status.textContent = live ? `Live scores · unofficial · updated ${ET(now)} · refreshes every ${Math.round(REFRESH / 1000)} s`
        : st.every(x => x === 'done') ? `All of this week's games are done · unofficial until results are settled · as of ${ET(now)}`
        : `This week: projections until kickoff · updated ${ET(now)}`;
      if (!st.every(x => x === 'done')) schedule(live ? REFRESH : Number(cfg.refresh?.normal_ms || 300000));
    } catch (e) {
      failures++;
      status.textContent = lastOk ? `STALE — live refresh failed (${e.message}); scores as of ${ET(lastOk)}` : `Live scores unavailable (${e.message}); showing projections`;
      schedule(Math.min(Number(cfg.refresh?.max_backoff_ms || 1800000), REFRESH * 2 ** Math.min(failures, 5)));
    } finally { busy = false; }
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); else { clearTimeout(timer); timer = null; } });
  refresh();
})();
