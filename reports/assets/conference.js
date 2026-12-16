/* conference.js -- reusable Conference page, data from reports/data/conferences/*.json. */
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fmt = value => value == null || !Number.isFinite(+value) ? '—' : (+value).toLocaleString('en-US', {maximumFractionDigits: 2});
  const pct = value => value == null || !Number.isFinite(+value) ? '—' : (+value * 100).toFixed(1) + '%';
  const params = new URLSearchParams(location.search);
  const indexUrl = 'data/conferences/index.json';
  let INDEX, DATA, sortKey = 'recordSort', sortDirection = -1, myTeam = null, renderToken = 0;
  let activitySortKey = 'team', activitySortDirection = 1;
  let allTimeSortKey = 'overallWins', allTimeSortDirection = -1, TROPHIES = [], trophyPoints = {}, CUP_ANNUAL = {}, legendView = 'team';
  let icSortKey = 'games', icSortDirection = -1, CUP_PRESTIGE = {}, recordsView = 'conference';

  function storedMyTeam() {
    try {
      const state = JSON.parse(localStorage.getItem('ncaa180.push') || '{}');
      const key = state.myTeam || ((state.follows || []).find(x => x && x.kind === 'team') || {}).key || '';
      const tail = String(key).split('|').slice(1).join('|'), colon = tail.lastIndexOf(':');
      return colon > 0 ? {short: tail.slice(0, colon), roster: tail.slice(colon + 1)} : null;
    } catch (_) { return null; }
  }

  function updateUrl(conf, year) {
    const next = new URL(location.href);
    next.searchParams.set('conference', conf.slug);
    next.searchParams.set('season', String(year));
    history.replaceState(null, '', next);
  }

  function conferenceForDefault() {
    if (params.get('conference')) {
      const selected = INDEX.conferences.find(c => c.slug === params.get('conference'));
      if (selected) return selected;
    }
    myTeam = storedMyTeam();
    if (myTeam) {
      const selected = INDEX.conferences.find(c => c.name.toLowerCase() === myTeam.short.toLowerCase());
      if (selected) return selected;
    }
    return INDEX.conferences.find(c => c.active) || INDEX.conferences[0];
  }

  function renderConferenceOptions(selected) {
    const conferences = INDEX.conferences.slice().sort((a, b) => {
      if (a.active !== b.active) return a.active ? -1 : 1;
      return a.name.localeCompare(b.name);
    });
    $('cf-conference').innerHTML = conferences.map(c => {
      const years = c.seasons;
      const note = c.active ? '' : ` · retired after ${years[years.length - 1] || 'unknown'}`;
      return `<option value="${esc(c.slug)}">${esc(c.name + note)}</option>`;
    }).join('');
    $('cf-conference').value = selected.slug;
  }

  function renderSeasonOptions(selectedYear) {
    const options = INDEX.seasons.map(year => `<option value="${year}">${year}</option>`).join('');
    $('cf-season').innerHTML = options;
    $('cf-season').value = String(selectedYear);
  }

  function teamMarkup(team, opts = {}) {
    const isMine = !opts.noMine && myTeam && myTeam.short.toLowerCase() === DATA.conference.name.toLowerCase() && myTeam.roster === String(team.roster);
    const logo = team.logo ? `<img src="${esc(team.logo)}" alt="" loading="lazy">` : '';
    const style = `--team-bg:${esc(team.bg || '#14213a')};--team-ink:${esc(team.ink || '#ffffff')}`;
    const teamName = team.href ? `<a href="${esc(team.href)}">${esc(team.team)}</a>` : `<span>${esc(team.team)}</span>`;
    const label = `<span class="cf-team${isMine ? ' is-mine' : ''}" style="${style}">${logo}${teamName}</span>`;
    // The My Team tag gets its own line so it never takes width from the team name.
    return isMine ? `<span class="cf-team-wrap">${label}<span class="cf-mine-tag">My Team</span></span>` : label;
  }

  function renderTable(season) {
    const body = $('cf-table').tBodies[0];
    const teams = (season ? season.teams : []).slice();
    teams.sort((a, b) => {
      const av = a[sortKey], bv = b[sortKey];
      if (typeof av === 'number' && typeof bv === 'number') return (av - bv) * sortDirection;
      return String(av ?? '').localeCompare(String(bv ?? ''), undefined, {numeric: true}) * sortDirection;
    });
    body.innerHTML = teams.map(t => `<tr>
      <td>${teamMarkup(t)}</td><td class="n">${esc(t.record)}</td><td class="n">${pct(t.winPct)}</td>
      <td class="n">${fmt(t.pf)}</td><td class="n">${fmt(t.pa)}</td><td class="n">${fmt(t.maxPf)}</td>
      <td class="n">${pct(t.efficiency)}</td><td class="n">${t.rank == null ? '—' : '#' + esc(t.rank)}</td>
      <td>${t.ccgChampion ? '🏆 ' : ''}${esc(t.postseason || '—')}</td>
    </tr>`).join('');
    document.querySelectorAll('#cf-table th').forEach(th => {
      th.setAttribute('aria-sort', th.dataset.sort === sortKey ? (sortDirection > 0 ? 'ascending' : 'descending') : 'none');
    });
  }

  function gameSide(side, meta, score, projection, winPct) {
    const name = meta ? teamMarkup(meta) : `<span class="cf-team">${esc(side.team || 'Unknown team')}</span>`;
    const val = score != null ? fmt(score) : projection != null ? `Proj ${fmt(projection)}` : '—';
    const pctText = winPct == null ? '' : `${pct(winPct / 100)} pregame win chance`;
    return `<div class="cf-game-side">${name}<strong class="cf-game-score">${val}</strong>${pctText ? `<small>${pctText}</small>` : ''}</div>`;
  }

  function renderHistoricalMatchups(season) {
    const games = season?.matchups || [];
    $('cf-games').innerHTML = games.slice().reverse().map(g => {
      const a = g.a || {}, b = g.b || {};
      const am = season.teams.find(t => String(t.roster) === String(a.roster) &&
        (!a.conferenceKey || t.conferenceKey === a.conferenceKey));
      const bm = season.teams.find(t => String(t.roster) === String(b.roster) &&
        (!b.conferenceKey || t.conferenceKey === b.conferenceKey));
      const status = g.status || 'Result unavailable';
      const result = g.winner ? `${g.winner} won` : status;
      return `<article class="cf-game"><div class="cf-game-head"><span>${esc(g.label || `Week ${g.week}`)}</span><span>${esc(result)}</span></div>
        <div class="cf-game-sides">${gameSide(a, am, a.score, null, null)}<span class="cf-game-mid">${g.kind === 'postseason' ? esc(g.event || 'Postseason') : 'vs.'}</span>${gameSide(b, bm, b.score, null, null)}</div></article>`;
    }).join('');
    $('cf-matchups-note').textContent = games.length ? `Completed ${season.year} regular-season and postseason results available in the published history.` :
      `No matchup history is available for ${season?.year || 'this season'} in the published source data.`;
  }

  // Event status groups: still-alive first, then the most recent eliminations, then seeds in order; anything else by name.
  function eventStatusRank(detail) {
    const d = String(detail || '');
    if (/^alive$/i.test(d)) return [0, 0, d];
    let m = d.match(/^eliminated\b.*?week\s+(\d+)/i);
    if (m) return [1, -Number(m[1]), d];
    m = d.match(/^seed\s+(\d+)/i);
    if (m) return [2, Number(m[1]), d];
    return [3, 0, d];
  }
  function eventStatusOrder(a, b) {
    const x = eventStatusRank(a), y = eventStatusRank(b);
    return x[0] - y[0] || x[1] - y[1] || x[2].localeCompare(y[2]);
  }

  function renderActiveEvents(season) {
    const section = $('cf-events'), box = $('cf-active-events');
    const jump = document.querySelector('.cf-jump a[href="#cf-events"]');
    const events = season?.activeEvents || [];
    if (!events.length) { section.hidden = true; if(jump) jump.hidden=true; box.innerHTML = ''; return; }
    section.hidden = false;
    if(jump) jump.hidden=false;
    const teamsByRoster = new Map((season.teams || []).map(t => [String(t.roster), t]));
    const groups = new Map();
    events.forEach(e => {
      const key = `${e.name}|${e.status}`;
      if (!groups.has(key)) groups.set(key, {name:e.name, status:e.status, byDetail:new Map()});
      const team = teamsByRoster.get(String(e.roster));
      if (!team) return;
      const detail = e.detail || '';
      const g = groups.get(key);
      if (!g.byDetail.has(detail)) g.byDetail.set(detail, []);
      g.byDetail.get(detail).push(team);
    });
    box.innerHTML = [...groups.values()].filter(g => g.byDetail.size).map(g => {
      const blocks = [...g.byDetail.entries()].sort((a, b) => eventStatusOrder(a[0], b[0])).map(([detail, teams]) => {
        teams.sort((a, b) => String(a.team).localeCompare(String(b.team)));
        const head = detail ? `<h4>${esc(detail)}</h4>` : '';
        return `<div class="cf-event-group">${head}<ul>${teams.map(team => `<li>${teamMarkup(team)}</li>`).join('')}</ul></div>`;
      }).join('');
      return `<article class="cf-event"><h3>${esc(g.name)}</h3><div class="cf-note">${esc(g.status)}</div>${blocks}</article>`;
    }).join('');
    if (!box.innerHTML) { section.hidden = true; if(jump) jump.hidden=true; }
    $('cf-events-note').textContent = 'Team participation and status come from the published event snapshots. Conference championship and postseason matchups are shown in Matchups.';
  }

  function yearsInRange() {
    let start = $('cf-all-start').value ? +$('cf-all-start').value : -Infinity;
    let end = $('cf-all-end').value ? +$('cf-all-end').value : Infinity;
    if (end < start) [start,end]=[end,start];
    return DATA.seasons.filter(s => s.year >= start && s.year <= end);
  }

  function resultFor(game, side) {
    if (game.tie) return 'tie';
    const winner = String(game.winner || '').trim().toLowerCase();
    if (winner && winner === String(side.team || '').trim().toLowerCase()) return 'win';
    if (winner && winner === String((side === game.a ? game.b : game.a)?.team || '').trim().toLowerCase()) return 'loss';
    if (game.a?.score == null || game.b?.score == null || side.score == null) return null;
    const a = Number(game.a.score), b = Number(game.b.score);
    if (Number.isFinite(a) && Number.isFinite(b)) {
      if (a === b) return 'tie';
      return Number(side.score) > Number((side === game.a ? game.b : game.a)?.score) ? 'win' : 'loss';
    }
    return null;
  }

  function recordText(w, l, t=0) { return `${w}-${l}${t ? `-${t}` : ''}`; }

  function uniqueTrophies(rows) {
    const seen=new Set();
    return rows.filter(t=>{
      const key=[t.Season,t.EventType,t.Event,t.Round,t.Conference,t.RosterID].join('|');
      if(seen.has(key)) return false;
      seen.add(key); return true;
    });
  }

  function aggregateAllTime(seasons, trophies) {
    const rows = new Map();
    const nationalTitles = new Map();
    const short = String(DATA.conference.name || '').trim().toLowerCase();
    const includedYears = new Set(seasons.map(s => String(s.year)));
    for (const t of uniqueTrophies(trophies)) {
      if (t.EventType === 'NationalTitle' && String(t.Conference || '').trim().toLowerCase() === short &&
          includedYears.has(String(t.Season)) && ['Final','Complete','Completed',''].includes(t.Status)) {
        const k = String(t.RosterID || '');
        nationalTitles.set(k, (nationalTitles.get(k) || 0) + 1);
      }
    }
    for (const season of seasons) {
      for (const t of season.teams || []) {
        const k = String(t.roster);
        if (!rows.has(k)) rows.set(k, {team:t, roster:k, seasons:0, regularWins:0, regularLosses:0, regularTies:0,
          overallWins:0, overallLosses:0, overallTies:0, bowlWins:0, bowlLosses:0, bowlTies:0,
          ccgWins:0, ccgLosses:0, ccgTies:0, cfpWins:0, cfpLosses:0, cfpTies:0,
          nitWins:0, nitLosses:0, nitTies:0, conferenceTitles:0, nationalTitles:0, pf:0, pa:0, totalGames:0});
        const r = rows.get(k);
        // Later seasons provide the current franchise label, logo and team-page link.
        r.team = t;
        r.seasons++;
        const w=Number(t.wins)||0, l=Number(t.losses)||0, tie=Number(t.ties)||0;
        r.regularWins+=w; r.regularLosses+=l; r.regularTies+=tie;
        r.overallWins+=w; r.overallLosses+=l; r.overallTies+=tie;
        const regGames=w+l+tie; r.totalGames+=regGames;
        if (t.pf != null && Number.isFinite(Number(t.pf))) r.pf+=Number(t.pf);
        if (t.pa != null && Number.isFinite(Number(t.pa))) r.pa+=Number(t.pa);
      }
      for (const game of season.matchups || []) {
        if (game.kind !== 'postseason' || !game.a || !game.b) continue;
        for (const side of [game.a, game.b]) {
          if (String(side.conferenceKey || '').toLowerCase() !== String(DATA.conference.leagueName || '').toLowerCase()) continue;
          const r = rows.get(String(side.roster));
          if (!r) continue;
          const result = resultFor(game, side);
          if (!result) continue;
          const isThirdPlace = game.event === 'Playoff' && String(game.label || '').toLowerCase().includes('third place');
          const category = game.event === 'CCG' ? 'ccg' : game.event === 'Playoff' ? (isThirdPlace ? 'bowl' : 'cfp') : game.event === 'NIT' ? 'nit' : game.event === 'Bowl' ? 'bowl' : null;
          r.overallWins += result === 'win' ? 1 : 0; r.overallLosses += result === 'loss' ? 1 : 0; r.overallTies += result === 'tie' ? 1 : 0;
          r.totalGames++;
          if (category) {
            r[category+'Wins'] += result === 'win' ? 1 : 0;
            r[category+'Losses'] += result === 'loss' ? 1 : 0;
            r[category+'Ties'] += result === 'tie' ? 1 : 0;
            if (category === 'ccg' && result === 'win') r.conferenceTitles++;
          }
          const own = Number(side.score), opp = Number((side === game.a ? game.b : game.a).score);
          if (Number.isFinite(own) && Number.isFinite(opp)) { r.pf += own; r.pa += opp; }
        }
      }
    }
    for (const [k, r] of rows) {
      const currentTeam=(DATA.seasons.find(s=>s.year===INDEX.currentSeason)?.teams||[]).find(t=>String(t.roster)===k);
      if (currentTeam) r.team=currentTeam;
      else r.team={...r.team,href:''};
      r.nationalTitles = nationalTitles.get(k) || 0;
      const games = r.overallWins+r.overallLosses+r.overallTies;
      r.winPct = games ? (r.overallWins + .5*r.overallTies) / games : null;
      r.ppg = games ? r.pf / games : null;
    }
    return [...rows.values()];
  }

  function initAllTimeFilters() {
    const years = INDEX.seasons.slice().sort((a,b)=>a-b);
    for (const id of ['cf-all-start','cf-all-end']) {
      const el = $(id); el.innerHTML = `<option value="">All</option>` + years.map(y=>`<option value="${y}">${y}</option>`).join('');
      el.value = '';
    }
    const optional = [['bowl','Bowl'],['ccg','CCG'],['cfp','CFP'],['nit','NIT'],['championships','Conf. titles'],['national','National titles'],['pf','Points for'],['pa','Points against'],['ppg','Points/game']];
    $('cf-all-column-options').innerHTML = optional.map(([key,label]) => `<label><input type="checkbox" data-column="${key}" ${['bowl','ccg','cfp','nit','championships','national'].includes(key)?'checked':''}> ${label}</label>`).join('');
    document.querySelectorAll('#cf-all-column-options input').forEach(input => input.addEventListener('change', () => {
      document.querySelectorAll(`[data-col="${input.dataset.column}"]`).forEach(el => { el.hidden = !input.checked; });
    }));
    document.querySelectorAll('#cf-all-column-options input').forEach(input => { if (!input.checked) document.querySelectorAll(`[data-col="${input.dataset.column}"]`).forEach(el=>el.hidden=true); });
  }

  function renderAllTime() {
    const seasons = yearsInRange();
    const rows = aggregateAllTime(seasons, TROPHIES).sort((a,b) => {
      const av=a[allTimeSortKey], bv=b[allTimeSortKey];
      if (allTimeSortKey === 'team') return String(av.team).localeCompare(String(bv.team),undefined,{numeric:true})*allTimeSortDirection;
      return ((Number(av)||0)-(Number(bv)||0))*allTimeSortDirection;
    });
    const body = $('cf-all-table').tBodies[0];
    body.innerHTML = rows.map(r => `<tr><td>${teamMarkup(r.team)}</td><td class="n">${recordText(r.overallWins,r.overallLosses,r.overallTies)}</td>
      <td class="n">${recordText(r.regularWins,r.regularLosses,r.regularTies)}</td><td class="n" data-col="bowl">${recordText(r.bowlWins,r.bowlLosses,r.bowlTies)}</td>
      <td class="n" data-col="ccg">${recordText(r.ccgWins,r.ccgLosses,r.ccgTies)}</td><td class="n" data-col="cfp">${recordText(r.cfpWins,r.cfpLosses,r.cfpTies)}</td>
      <td class="n" data-col="nit">${recordText(r.nitWins,r.nitLosses,r.nitTies)}</td><td class="n">${pct(r.winPct)}</td>
      <td class="n" data-col="championships">${fmt(r.conferenceTitles)}</td><td class="n" data-col="national">${fmt(r.nationalTitles)}</td>
      <td class="n" data-col="pf">${fmt(r.pf)}</td><td class="n" data-col="pa">${fmt(r.pa)}</td><td class="n" data-col="ppg">${fmt(r.ppg)}</td><td class="n">${fmt(r.seasons)}</td></tr>`).join('');
    const sum=key=>rows.reduce((n,r)=>n+(Number(r[key])||0),0);
    const titles=sum('conferenceTitles'), national=sum('nationalTitles'), pf=sum('pf'), pa=sum('pa'), seasonsPlayed=sum('seasons');
    const totalGames=sum('overallWins')+sum('overallLosses')+sum('overallTies');
    const extRecord=key=>recordText(sum(key+'Wins'),sum(key+'Losses'),sum(key+'Ties'));
    $('cf-all-table').tFoot.innerHTML = `<tr class="cf-total"><td>Conference totals</td><td>—</td><td>—</td><td data-col="bowl">${extRecord('bowl')}</td><td data-col="ccg">—</td><td data-col="cfp">${extRecord('cfp')}</td><td data-col="nit">${extRecord('nit')}</td><td>—</td><td data-col="championships">${fmt(titles)}</td><td data-col="national">${fmt(national)}</td><td data-col="pf">${fmt(pf)}</td><td data-col="pa">${fmt(pa)}</td><td data-col="ppg">${fmt(totalGames?pf/totalGames:null)}</td><td>${fmt(seasonsPlayed)}</td></tr>`;
    document.querySelectorAll('#cf-all-column-options input').forEach(input => document.querySelectorAll(`[data-col="${input.dataset.column}"]`).forEach(el => {el.hidden=!input.checked;}));
    document.querySelectorAll('#cf-all-table th[data-sort]').forEach(th => th.setAttribute('aria-sort', th.dataset.sort===allTimeSortKey ? (allTimeSortDirection>0?'ascending':'descending'):'none'));
    $('cf-all-time-note').textContent = `${rows.length} franchises · ${$('cf-all-start').value || 'all seasons'} through ${$('cf-all-end').value || 'latest season'}. Overall includes each regular-season game once plus recorded postseason games. Playoff bowls are classified as CFP and are not also counted as bowls. Conference totals include additive points and titles; balanced wins/losses are intentionally not totaled.`;
  }

  function trophyImpact(t) {
    const points = t.EventType === 'PlayoffRound' ? (trophyPoints.PlayoffRound || {})[t.Round] : trophyPoints[t.EventType];
    return Number(points) || 0;
  }

  function trophyRow(t) {
    const card = NCAATrophy.html(t, null, null, null, {width:160, prefix:'../'});
    const manager = t.ManagerName ? ` · ${esc(t.ManagerName)}` : '';
    const label = t.EventType === 'PlayoffRound' ? `${t.Event} · ${t.Round}` : t.Event;
    return `<div class="cf-trophy-row">${card}<div class="cf-trophy-meta"><strong>${esc(t.Team)}</strong><br>${esc(t.Season)} · ${esc(label)}${manager}</div></div>`;
  }

  // Completed Conference Cup seasons won by this conference: rank 1, as on the Cup page (provisional seasons are left out; ties share the Cup).
  function conferenceCupWins(name) {
    const want = String(name || '').trim().toLowerCase(), wins = [];
    for (const [year, season] of Object.entries(CUP_ANNUAL || {})) {
      if (!season || season.provisional || !(season.rows || []).length) continue;
      if (season.rows.some(r => r.rank === 1 && String(r.conference).trim().toLowerCase() === want)) wins.push(+year);
    }
    return wins.sort((a, b) => b - a);
  }
  function cupRow(year) {
    const name = DATA.conference.name;
    let card = '';
    try { card = NCAATrophy.html({EventType:'ConferenceCup', Event:'Conference Cup', Season:year, Team:name}, null, null, null, {width:160, prefix:'../'}); } catch (_) {}
    return `<div class="cf-trophy-row">${card}<div class="cf-trophy-meta"><strong>${esc(name)}</strong><br>${esc(year)} · Conference Cup</div></div>`;
  }

  function conferenceTrophies() {
    const conf = String(DATA.conference.name || '').trim().toLowerCase();
    const rows = uniqueTrophies(TROPHIES.filter(t => String(t.Conference || '').trim().toLowerCase() === conf && ['Final','Complete','Completed',''].includes(t.Status)));
    const rank = arr => arr.slice().sort((a,b)=>trophyImpact(b)-trophyImpact(a)||Number(b.Season)-Number(a.Season)||String(a.Event).localeCompare(String(b.Event)));
    const national = rank(rows.filter(t=>t.EventType==='NationalTitle'));
    const nationalHtml = national.length ? `<h3>National championships · ${national.length}</h3><div class="cf-trophy-grid">${national.map(trophyRow).join('')}</div>` : '<p class="cf-note">No national championship trophies are recorded for this conference.</p>';
    // Conference Cup wins sit right below national championships, ahead of every other collection.
    const cups = conferenceCupWins(DATA.conference.name);
    const cupHtml = cups.length ? `<h3>Conference Cup wins · ${cups.length}</h3><div class="cf-trophy-grid">${cups.map(cupRow).join('')}</div>` : '';
    $('cf-national-trophies').innerHTML = nationalHtml + cupHtml;
    const sets = [
      ['NIT championships', rows.filter(t=>t.EventType==='NIT')],
      ['Playoff bowl victories', rows.filter(t=>t.EventType==='PlayoffRound')],
      ['Other bowl victories', rows.filter(t=>t.EventType==='Bowl')],
      ['Other event trophies', rows.filter(t=>!['NationalTitle','CCG','NIT','PlayoffRound','Bowl'].includes(t.EventType))]
    ].filter(([,items])=>items.length);
    $('cf-trophy-collections').innerHTML = sets.map(([label,items])=>`<details><summary>${esc(label)} · ${items.length}</summary><div class="cf-trophy-grid">${rank(items).map(trophyRow).join('')}</div></details>`).join('');
    $('cf-trophy-note').textContent = 'Trophies are sourced from the shared trophy ledger and engraved with the original NCAA 180 assets. CCG trophies are reserved for Conference Championship History. Trophy collections sort by the configured Legend Score impact; each ledger trophy is shown once.';
  }

  // Completed conference championship games in a season's matchups: [{champion, runner}] (sides).
  function seasonCcgResults(season) {
    const out = [];
    const conferenceKey = season.teams?.[0]?.conferenceKey;
    for (const g of season.matchups || []) {
      if (g.kind !== 'postseason' || g.event !== 'CCG') continue;
      const a = g.a || {}, b = g.b || {};
      if (!conferenceKey || (a.conferenceKey !== conferenceKey && b.conferenceKey !== conferenceKey)) continue;
      if (a.conferenceKey !== b.conferenceKey || !g.winner) continue;
      const winner = String(g.winner).toLowerCase();
      const champion = winner === String(a.team).toLowerCase() ? a : winner === String(b.team).toLowerCase() ? b : null;
      if (champion) out.push({champion, runner: champion === a ? b : a});
    }
    return out;
  }

  function conferenceChampionshipHistory() {
    const games=[];
    for (const season of DATA.seasons) for (const {champion, runner} of seasonCcgResults(season)) {
      const currentTeams=DATA.seasons.find(s=>s.year===INDEX.currentSeason)?.teams||[];
      const currentChampion=currentTeams.find(t=>String(t.roster)===String(champion.roster));
      const currentRunner=currentTeams.find(t=>String(t.roster)===String(runner.roster));
      games.push({year:season.year,champion:currentChampion||{...champion,href:''},runner:currentRunner||{...runner,href:''},score:`${fmt(champion.score)}–${fmt(runner.score)}`});
    }
    games.sort((a,b)=>b.year-a.year);
    const conf=String(DATA.conference.name||'').trim().toLowerCase();
    const ccgTrophies=TROPHIES.filter(t=>t.EventType==='CCG' && String(t.Conference||'').trim().toLowerCase()===conf && ['Final','Complete','Completed',''].includes(t.Status));
    const options=[...new Set(ccgTrophies.map(t=>String(t.Season)))].sort((a,b)=>Number(b)-Number(a));
    const select=$('cf-ccg-season'), previous=select.value;
    select.innerHTML=options.map(y=>`<option value="${esc(y)}">${esc(y)}</option>`).join('');
    if (options.includes(previous)) select.value=previous; else if(options.length) select.value=options[0];
    const featured=ccgTrophies.find(t=>String(t.Season)===select.value);
    $('cf-ccg-feature').hidden=!featured;
    $('cf-ccg-feature').innerHTML=featured ? `${NCAATrophy.html(featured,null,null,null,{width:190,prefix:'../'})}<div><strong>${esc(featured.Team)}</strong><br>${esc(featured.Season)} ${esc(featured.Event)}${featured.ManagerName?` · ${esc(featured.ManagerName)}`:''}</div>` : '';
    const titles=new Map(); games.forEach(g=>{const k=String(g.champion.roster);titles.set(k,(titles.get(k)||0)+1);});
    $('cf-ccg-table').tBodies[0].innerHTML=games.map(g=>`<tr><td>${g.year}</td><td>${teamMarkup(g.champion)}</td><td>${teamMarkup(g.runner)}</td><td>${esc(g.score)}</td><td class="n">${fmt(titles.get(String(g.champion.roster)))}</td></tr>`).join('');
    $('cf-ccg-note').textContent=games.length?`${games.length} completed championship games are present in matchup history. A missing trophy can reflect missing ledger or source coverage; it is not inferred from a standings row.`:'No completed CCG results are available in the published matchup history.';
  }

  // Legend Score (task 5.29.5): By Team follows the franchise (Conference + roster ID); By Manager counts only
  // points earned in this Conference, with the manager's full-career national rank.
  const ordinal = n => { const s = ['th','st','nd','rd'], v = n % 100; return n + (s[(v - 20) % 10] || s[v] || s[0]); };
  function latestTeam(roster) {
    let found = null;
    for (const season of DATA.seasons || []) for (const t of season.teams || []) if (String(t.roster) === String(roster)) found = t;
    return found;
  }
  function renderLegend() {
    const L = DATA.legend, body = $('cf-legend-table').tBodies[0], note = $('cf-legend-note');
    document.querySelectorAll('.cf-legend-views button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.view === legendView)));
    if (!L || !(L.teams || []).length) {
      body.innerHTML = '';
      note.textContent = 'No Legend Score data is available for this conference.';
      return;
    }
    const byTeam = legendView === 'team';
    $('cf-legend-subject').textContent = byTeam ? 'Team' : 'Manager';
    const national = (rank, of) => rank ? `${ordinal(rank)} of ${of}` : '—';
    const span = (a, b) => a === b ? String(a) : `${a}–${b}`;
    body.innerHTML = byTeam ? L.teams.map(r => {
      const team = latestTeam(r.roster);
      const label = team ? teamMarkup(team) : esc(`Roster ${r.roster}`);
      return `<tr><td class="n">${r.conferenceRank}</td><td>${label}</td><td class="n" title="${esc(span(r.firstSeason, r.lastSeason))}">${r.seasons}</td><td class="n cf-legend-total">${fmt(r.score)}</td><td class="n">${national(r.nationalRank, L.nationalTeams)}</td></tr>`;
    }).join('') : L.managers.map(r => {
      const team = latestTeam(r.roster);
      const former = r.lastSeason < L.throughSeason ? ` <span class="cf-note">through ${r.lastSeason}</span>` : '';
      // A former manager's old team is not tagged My Team: the tag belongs to whoever runs that team now.
      const who = `<div class="cf-legend-manager"><strong>${esc(r.manager)}${former}</strong>${team ? teamMarkup(team, {noMine: !!former}) : ''}</div>`;
      return `<tr><td class="n">${r.conferenceRank}</td><td>${who}</td><td class="n" title="${esc(span(r.firstSeason, r.lastSeason))}">${r.seasons}</td><td class="n cf-legend-total">${fmt(r.score)}</td><td class="n">${national(r.nationalRank, L.nationalManagers)}</td></tr>`;
    }).join('');
    const name = DATA.conference.name;
    const total = `${name} total: ${fmt(L.total)} Legend points` + (L.totalRank ? `, ${ordinal(L.totalRank)} of ${L.conferences} conferences.` : '.');
    note.textContent = byTeam
      ? `${total} Team scores follow the franchise (conference and roster) through manager changes; national rank is among every NCAA 180 franchise. Scores use the Managers page Legend points, through the ${L.throughSeason} season so far. Seasons without a manager add no points.`
      : `${total} Manager scores count only points earned in the ${name}, former managers included; national rank is the manager's full NCAA 180 career on the Managers page. The team shown is the last one managed here. Through the ${L.throughSeason} season so far.`;
  }

  function matrixLogo(team) {
    const info = INDEX.teamLogos?.[team.team];
    if (!info) return team.logo
      ? `<img class="cf-h2h-logo-tile" src="${esc(team.logo)}" style="--logo-tile:${esc(team.bg)}" alt="" loading="lazy">`
      : '';
    const dark = info.dark || info.light;
    const tile = info.dark ? '' : ' cf-h2h-logo-tile';
    return `<img class="tl-hd" src="${esc(info.light)}" alt="" loading="lazy">
      <img class="tl-d${tile}" src="${esc(dark)}" alt="" loading="lazy">`;
  }

  function counted(amount, singular, plural = singular + 's') {
    return `${amount} ${amount === 1 ? singular : plural}`;
  }

  function renderHeadToHead() {
    const kind = $('cf-h2h-kind'), table = $('cf-h2h-table');
    const from = +$('cf-h2h-start').value || -Infinity, through = +$('cf-h2h-end').value || Infinity;
    const start = Math.min(from, through), end = Math.max(from, through);
    const inRange = year => year >= start && year <= end;
    const seasons = DATA.seasons.filter(s => inRange(s.year));
    const missingSeasons = DATA.conference.knownSeasons.filter(year => inRange(year) && !seasons.some(s => s.year === year));
    const teams = new Map(), pairs = new Map();
    const regular = kind.value !== 'postseason', postseason = kind.value !== 'regular';
    const pairKey = (a, b) => JSON.stringify([a, b].sort());

    for (const season of seasons) {
      const members = new Map(season.teams.map(team => [String(team.roster), team]));
      members.forEach((team, id) => teams.set(id, team));
      const regularGames = (season.matchups || []).filter(game => game.kind === 'regular');
      const regularMembers = new Set(regularGames.flatMap(game => [String(game.a?.roster), String(game.b?.roster)]));
      const entries = [...(regular ? regularGames : []), ...(postseason ? season.headToHeadPostseason || [] : [])];
      const rosterIds = [...members.keys()];
      for (const [i, a] of rosterIds.entries()) {
        for (const b of rosterIds.slice(i + 1)) {
          const key = pairKey(a, b);
          const pair = pairs.get(key) || {games: [], missing: false, pending: false};
          pair.missing ||= (regular && (!regularMembers.has(a) || !regularMembers.has(b))) ||
            (postseason && !Array.isArray(season.headToHeadPostseason));
          pairs.set(key, pair);
        }
      }
      for (const game of entries) {
        const a = String(game.a?.roster), b = String(game.b?.roster);
        if (game.kind === 'regular' && (game.a?.conferenceKey !== members.get(a)?.conferenceKey ||
            game.b?.conferenceKey !== members.get(b)?.conferenceKey)) continue;
        const pair = pairs.get(pairKey(a, b));
        if (!pair || !members.has(a) || !members.has(b)) continue;
        if (game.status === 'Final' && resultFor(game, game.a)) pair.games.push({year: season.year, game});
        else if (game.status === 'Pending') pair.pending = true;
        else pair.missing = true;
      }
    }
    const rows = [...teams.values()].sort((a, b) => a.team.localeCompare(b.team));
    const isMine = team => myTeam?.short.toLowerCase() === DATA.conference.name.toLowerCase() && myTeam.roster === String(team.roster);
    const teamHeader = team => `<span class="cf-h2h-team">${matrixLogo(team)}
      <span>${esc(team.team)}${isMine(team) ? '<span class="cf-mine-tag">My Team</span>' : ''}</span></span>`;
    const range = seasons.length ? ` · ${seasons[0].year}${seasons.length > 1 ? `–${seasons.at(-1).year}` : ''}` : '';
    const missingNote = missingSeasons.length ? ` Standings unavailable for ${missingSeasons.join(', ')}.` : '';
    $('cf-h2h-summary').textContent = `${DATA.conference.name} · ${kind.selectedOptions[0].textContent}${range}.` +
      (rows.length ? missingNote : ` No team history is available in this range.${missingNote}`);
    table.parentElement.hidden = !rows.length;
    table.tHead.innerHTML = rows.length ? `<tr><th scope="col">Row team</th>${rows.map(team =>
      `<th scope="col" class="${isMine(team) ? 'cf-h2h-mine' : ''}">${teamHeader(team)}</th>`).join('')}</tr>` : '';
    table.tBodies[0].innerHTML = rows.map((row, i) => `<tr>
      <th scope="row" class="${isMine(row) ? 'cf-h2h-mine' : ''}">${teamHeader(row)}</th>
      ${rows.map((col, j) => {
        const cls = isMine(row) || isMine(col) ? ' class="cf-h2h-mine"' : '';
        if (i === j) return `<td${cls}><span aria-label="Same team">—</span></td>`;
        const pair = pairs.get(pairKey(String(row.roster), String(col.roster)));
        if (!pair) return `<td${cls}>${missingSeasons.length ? 'Unavailable' : 'No overlap'}</td>`;
        const incomplete = pair.missing || missingSeasons.length > 0;
        const counts = {win: 0, loss: 0, tie: 0};
        for (const {game} of pair.games) {
          const side = String(game.a.roster) === String(row.roster) ? game.a : game.b;
          counts[resultFor(game, side)]++;
        }
        if (!pair.games.length) return `<td${cls}>${incomplete ? 'Unavailable' : pair.pending ? 'Pending' : 'No games'}</td>`;
        const wins = (counts.win + counts.tie / 2) / pair.games.length;
        const result = wins > .5 ? 'winning' : wins < .5 ? 'losing' : 'even';
        const shade = Math.round(12 + Math.abs(wins - .5) * 30);
        const record = `${counts.win}–${counts.loss}${counts.tie ? `–${counts.tie}` : ''}`;
        const tieLabel = counts.tie ? `, ${counted(counts.tie, 'tie')}` : '';
        const label = `${row.team} vs. ${col.team}, ${counted(counts.win, 'win')}, ${counted(counts.loss, 'loss', 'losses')}${tieLabel}, ${pct(wins)}` +
          (incomplete ? ', incomplete coverage' : '');
        return `<td${cls} data-result="${result}" style="--h2h-strength:${shade}%">
          <button type="button" data-row="${i}" data-col-index="${j}" aria-haspopup="dialog" aria-label="${esc(label)}" title="${esc(label)}">${record}${incomplete ? '*' : ''}</button></td>`;
      }).join('')}</tr>`).join('');

    table.onclick = event => {
      const cell = event.target.closest('button[data-row]');
      if (!cell) return;
      const row = rows[+cell.dataset.row], col = rows[+cell.dataset.colIndex];
      const pair = pairs.get(pairKey(String(row.roster), String(col.roster)));
      $('cf-h2h-detail-title').textContent = `${row.team} vs. ${col.team}`;
      const games = pair.games.slice().sort((a, b) => b.year - a.year || b.game.week - a.game.week);
      const incomplete = pair.missing || missingSeasons.length > 0;
      $('cf-h2h-meetings').innerHTML = `<p>${esc(cell.getAttribute('aria-label'))}.</p><ol>` + games.map(({year, game}) => {
        const [a, b] = String(game.a.roster) === String(row.roster) ? [game.a, game.b] : [game.b, game.a];
        const result = {win: 'Win', loss: 'Loss', tie: 'Tie'}[resultFor(game, a)];
        return `<li><strong>${year} · ${esc(game.label)} · ${result}</strong><br>${esc(a.team)} ${fmt(a.score)} · ${esc(b.team)} ${fmt(b.score)}</li>`;
      }).join('') + '</ol>' + (incomplete ? '<p>Some results in this range are unavailable.</p>' : '');
      $('cf-h2h-detail').showModal();
    };
  }

  function conferenceTile(conf) {
    if (!conf || !conf.logo) return '';
    // Same white tile as the page header logo (#221): conference art is drawn for a light background.
    return `<img src="${esc(conf.logo)}" alt="" loading="lazy">`;
  }

  // CP-10: interconference postseason records, aggregated by opponent conference.
  function aggregateInterconference(seasons, kind) {
    const rows = new Map();
    let pending = 0, unscored = 0;
    for (const season of seasons) {
      for (const game of season.interconferencePostseason || []) {
        if (kind !== 'all' && game.category !== kind) continue;
        if (game.status !== 'Final' || !game.result) { if (game.status === 'Pending') pending++; continue; }
        const key = game.opponentSlug || game.opponentName;
        const row = rows.get(key) || {slug: game.opponentSlug, name: game.opponentName, games: 0, wins: 0, losses: 0,
          pf: 0, pa: 0, scored: 0};
        row.games++;
        row[game.result === 'win' ? 'wins' : 'losses']++;
        if (Number.isFinite(game.pf) && Number.isFinite(game.pa)) { row.pf += game.pf; row.pa += game.pa; row.scored++; }
        else unscored++;
        rows.set(key, row);
      }
    }
    const finish = row => {
      row.winPct = row.games ? row.wins / row.games : null;
      row.recordSort = row.winPct ?? -1;
      row.complete = row.scored === row.games;
      row.margin = row.scored ? (row.pf - row.pa) / row.scored : null;
      if (!row.scored) row.pf = row.pa = null;
      return row;
    };
    const list = [...rows.values()].map(finish);
    const total = finish(list.reduce((t, r) => ({...t, games: t.games + r.games, wins: t.wins + r.wins, losses: t.losses + r.losses,
      pf: t.pf + (r.pf || 0), pa: t.pa + (r.pa || 0), scored: t.scored + r.scored}), {games: 0, wins: 0, losses: 0, pf: 0, pa: 0, scored: 0}));
    return {rows: list, total, pending, unscored};
  }

  function renderInterconference() {
    const kind = $('cf-ic-kind').value;
    const from = +$('cf-ic-start').value || -Infinity, through = +$('cf-ic-end').value || Infinity;
    const start = Math.min(from, through), end = Math.max(from, through);
    const inRange = year => year >= start && year <= end;
    const seasons = DATA.seasons.filter(s => inRange(s.year));
    const covered = seasons.filter(s => Array.isArray(s.interconferencePostseason));
    const missing = DATA.conference.knownSeasons.filter(year => inRange(year) && !covered.some(s => s.year === year));
    const {rows, total, pending, unscored} = aggregateInterconference(covered, kind);
    rows.sort((a, b) => {
      if (icSortKey === 'name') return a.name.localeCompare(b.name) * icSortDirection;
      const av = a[icSortKey] ?? -Infinity, bv = b[icSortKey] ?? -Infinity;
      return (av - bv) * icSortDirection || b.games - a.games || a.name.localeCompare(b.name);
    });
    const season = $('cf-season').value;
    const opponent = row => {
      const conf = INDEX.conferences.find(c => c.slug === row.slug);
      const label = `<span class="cf-ic-conf">${conferenceTile(conf)}<span>${esc(row.name)}</span></span>`;
      return row.slug ? `<a href="conference.html?${new URLSearchParams({conference: row.slug, season})}">${label}</a>` : label;
    };
    const points = (row, key) => row[key] == null ? '—' : fmt(row[key]) + (row.complete ? '' : '*');
    const margin = row => row.margin == null ? '—' : (row.margin > 0 ? '+' : '') + fmt(row.margin) + (row.complete ? '' : '*');
    const cells = row => `<td class="n">${fmt(row.games)}</td><td class="n">${recordText(row.wins, row.losses)}</td>
      <td class="n">${pct(row.winPct)}</td><td class="n">${points(row, 'pf')}</td><td class="n">${points(row, 'pa')}</td><td class="n">${margin(row)}</td>`;
    const table = $('cf-ic-table');
    table.tBodies[0].innerHTML = rows.length ? rows.map(row => `<tr><td>${opponent(row)}</td>${cells(row)}</tr>`).join('') :
      `<tr><td colspan="7">${covered.length ? 'No completed interconference games in this selection.' : 'No published postseason results in this selection.'}</td></tr>`;
    table.tFoot.innerHTML = rows.length ? `<tr class="cf-total"><td>Totals</td>${cells(total)}</tr>` : '';
    table.querySelectorAll('th[data-sort]').forEach(th => th.setAttribute('aria-sort',
      th.dataset.sort === icSortKey ? (icSortDirection > 0 ? 'ascending' : 'descending') : 'none'));
    const range = covered.length ? ` · ${covered[0].year}${covered.length > 1 ? `–${covered.at(-1).year}` : ''}` : '';
    const notes = [];
    if (missing.length) notes.push(`No published postseason results for ${missing.join(', ')}.`);
    if (pending) notes.push(`${counted(pending, 'game')} not yet final.`);
    if (unscored) notes.push(`* Points exclude ${counted(unscored, 'game')} without a recorded score.`);
    $('cf-ic-summary').textContent = `${DATA.conference.name} · ${$('cf-ic-kind').selectedOptions[0].textContent}${range}. ` + notes.join(' ');
  }

  // CP-11: one row per season, built from the same per-season data as the other sections.
  function seasonHistory() {
    const name = DATA.conference.name;
    return DATA.seasons.map(season => {
      const teams = season.teams || [];
      const live = season.year === INDEX.currentSeason;
      // The current season's postseason is still being played (live games are fetched by Matchups), so its
      // records stay — until it moves to the published archive.
      const known = !live && teams.length > 0 && teams.every(t => t.postseason != null);
      const post = known ? aggregateAllTime([season], TROPHIES) : [];
      const sum = key => post.reduce((n, r) => n + (Number(r[key]) || 0), 0);
      const rec = cat => ({w: sum(cat + 'Wins'), l: sum(cat + 'Losses'), t: sum(cat + 'Ties')});
      const cfp = rec('cfp'), nit = rec('nit'), bowl = rec('bowl');
      const wins = cfp.w + nit.w + bowl.w, games = wins + cfp.l + nit.l + bowl.l + cfp.t + nit.t + bowl.t;
      const scored = teams.filter(t => t.pf != null && (t.wins + t.losses + t.ties));
      const regGames = scored.reduce((n, t) => n + t.wins + t.losses + t.ties, 0);
      const cup = (CUP_ANNUAL[season.year]?.rows || []).find(r => r.conference === name);
      const prestige = (CUP_PRESTIGE[season.year] || []).find(r => r.conference === name);
      return {
        year: season.year, members: season.members, live, known,
        champion: (() => { const side = seasonCcgResults(season)[0]?.champion;
          // The current season's CCG is not in the archived matchups yet; the season feed names its winner.
          return side ? (teams.find(t => String(t.roster) === String(side.roster)) || {...side, href: ''}) : (teams.find(t => String(t.roster) === String(season.ccgWinnerRoster)) || null); })(),
        cfpBids: known ? post.filter(r => r.cfpWins + r.cfpLosses + r.cfpTies > 0).length : null,
        cfp, nit, bowl, postGames: games, postWinPct: known && games ? (wins + 0.5 * (cfp.t + nit.t + bowl.t)) / games : null,
        nationalTitles: known && TROPHIES.length ? sum('nationalTitles') : null,
        top25: season.top25 || null,
        ppg: regGames ? scored.reduce((n, t) => n + t.pf, 0) / regGames : null,
        cup: cup ? {total: cup.total, rank: cup.rank, of: CUP_ANNUAL[season.year].rows.length, provisional: CUP_ANNUAL[season.year].provisional} : null,
        prestige: prestige ? {grade: prestige.grade, rank: prestige.rank, of: CUP_PRESTIGE[season.year].length} : null,
        legend: DATA.legend?.bySeason?.[season.year] ?? null,
        transactionsPerTeam: season.activity?.coverage === 'available' && season.activity.transactions != null && season.members
          ? season.activity.transactions / season.members : null,
      };
    });
  }

  function renderHistory() {
    const rows = seasonHistory();
    const recordCell = (r, h) => h.known ? recordText(r.w, r.l, r.t) + (h.live ? '*' : '') : '—';
    $('cf-history-table').tBodies[0].innerHTML = rows.slice().reverse().map(h => `<tr>
      <th scope="row">${h.year}</th><td class="n">${fmt(h.members)}</td>
      <td>${h.champion ? teamMarkup(h.champion) : '—'}</td>
      <td class="n">${h.cfpBids ?? '—'}</td><td class="n">${recordCell(h.cfp, h)}</td><td class="n">${recordCell(h.nit, h)}</td><td class="n">${recordCell(h.bowl, h)}</td>
      <td class="n">${h.nationalTitles ?? '—'}</td>
      <td class="n">${h.top25 ? h.top25.count + (h.top25.poll === 'Final' ? '' : '*') : '—'}</td>
      <td class="n">${h.ppg == null ? '—' : h.ppg.toFixed(2)}</td>
      <td class="n">${h.cup ? h.cup.total.toFixed(1) + (h.cup.provisional ? '*' : '') : '—'}</td>
      <td class="n">${h.cup ? `${h.cup.rank} of ${h.cup.of}` : '—'}</td>
      <td class="n">${h.prestige ? `${esc(h.prestige.grade)} · ${h.prestige.rank} of ${h.prestige.of}` : '—'}</td></tr>`).join('');
    const live = rows.find(h => h.live);
    $('cf-history-summary').textContent = `${DATA.conference.name} · ${rows.length} ${rows.length === 1 ? 'season' : 'seasons'}` +
      (live ? ` · ${live.year} is in progress: postseason records appear once its results are published; * marks the latest weekly Top 25 and a provisional Cup.` : '.');
    const C = window.NCAALineChart;
    if (!C) return;
    const x = rows.map(h => String(h.year));
    const national = year => (INDEX.national || {})[year] || {};
    let running = 0;
    const legendCum = rows.map(h => h.legend == null ? null : (running += h.legend));
    const one = v => v == null ? '—' : (+v).toFixed(1);
    const charts = [
      C.lineChart({x, title: 'Standard points per game', fmtY: one, height: 200,
        series: [{name: DATA.conference.name, short: DATA.conference.name, values: rows.map(h => h.ppg), cls: 's1'},
                 {name: 'National average', short: 'National', values: rows.map(h => national(h.year).ppg ?? null), cls: 's2'}]}),
      C.lineChart({x, title: 'Teams in the final Top 25', fmtY: v => String(Math.round(v)), yMin: 0, height: 180,
        yMax: Math.max(4, Math.ceil(Math.max(0, ...rows.map(h => h.top25?.count || 0)) / 4) * 4),
        series: [{name: 'Top 25 teams', short: 'Top 25', values: rows.map(h => h.top25 ? h.top25.count : null), cls: 's1'}]}),
      C.lineChart({x, title: 'Postseason win % (CFP, NIT, bowls)', fmtY: v => (v * 100).toFixed(0) + '%', yMin: 0, yMax: 1, height: 180,
        series: [{name: 'Postseason win %', short: 'Win %', values: rows.map(h => h.postWinPct), cls: 's1'}]}),
      C.lineChart({x, title: 'Legend Score, cumulative', fmtY: v => Math.round(v).toLocaleString('en-US'), yMin: 0, height: 180,
        series: [{name: 'Legend Score', short: 'Total', values: legendCum, cls: 's1'}]}),
      C.lineChart({x, title: 'Transactions per team', fmtY: one, yMin: 0, height: 200,
        series: [{name: DATA.conference.name, short: DATA.conference.name, values: rows.map(h => h.transactionsPerTeam), cls: 's1'},
                 {name: 'National average', short: 'National', values: rows.map(h => national(h.year).transactionsPerTeam ?? null), cls: 's2'}]}),
    ];
    const box = $('cf-history-charts');
    box.innerHTML = charts.join('');
    C.wireCharts(box);
  }

  // CP-12: the Records page's lists, filtered to this conference at build time (records_page.py rankings).
  function franchiseRecords() {
    const rows = aggregateAllTime(DATA.seasons, TROPHIES);
    const list = (title, key, value) => {
      const ranked = rows.filter(r => r[key] > 0).sort((a, b) => b[key] - a[key] || a.team.team.localeCompare(b.team.team)).slice(0, 5);
      let rank = 0, last = null;
      return {section: 'Franchise', title, rows: ranked.map((r, i) => {
        if (r[key] !== last) { rank = i + 1; last = r[key]; }
        return {Rank: rank, Team: r.team.team, Value: value(r), Detail: `${r.seasons} ${r.seasons === 1 ? 'season' : 'seasons'}`};
      })};
    };
    const postWins = r => r.cfpWins + r.bowlWins + r.nitWins;
    rows.forEach(r => { r.postWins = postWins(r); });
    return [list('Most conference titles', 'conferenceTitles', r => String(r.conferenceTitles)),
            list('Most postseason wins (CFP, bowls, NIT)', 'postWins', r => `${r.postWins}-${r.cfpLosses + r.bowlLosses + r.nitLosses}`)]
      .filter(l => l.rows.length);
  }

  function recordItem(r, national) {
    const year = r.Year != null && r.Category !== 'Champion' && r.Category !== 'Titles' && r.Category !== 'Milestone' ? `${r.Year} · ` : '';
    const teams = String(r.Team || '').split('|').filter(Boolean).map(esc).join(' / ');
    const who = r.Owner ? ` <span class="cf-note">(${esc(r.Owner)})</span>` : '';
    const rank = r.Category === 'Champion' ? r.Year : (r.Category === 'Milestone' ? '' : (r.Rank ?? ''));
    const live = r.Live && r.Year === DATA.records?.season ? `<span class="live">${esc(r.Year)}</span>` : '';
    return `<li><span class="k">${esc(rank)}</span><span><b>${teams || esc(r.Owner || '')}</b>${teams ? who : ''}${live}
      <small>${esc(year)}${esc(r.Detail || '')}${national && r.League ? ` · ${esc(r.League)}` : ''}</small></span>
      <span class="v">${esc(r.Value ?? '')}${r.Dagger ? ' †' : ''}</span></li>`;
  }

  function renderRecords() {
    $('cf-draft-select').addEventListener('change', () => { if (DATA) renderDrafts(DATA.seasons.find(s => s.year === +$('cf-season').value), +$('cf-season').value); });
  document.querySelectorAll('[data-records]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.records === recordsView)));
    const book = DATA.records, box = $('cf-records-lists');
    if (!book) {
      box.innerHTML = '';
      $('cf-records-summary').textContent = 'The record book is unavailable in the published data.';
      return;
    }
    const national = recordsView === 'national';
    const lists = national ? book.national : [...franchiseRecords(), ...book.conference];
    box.innerHTML = lists.map(l => `<article><h3>${esc(l.title)}<small>${esc(l.section)}</small></h3><ol>${l.rows.map(r => recordItem(r, national)).join('')}</ol></article>`).join('') ||
      `<p class="cf-note">No ${DATA.conference.name} team holds a national top-list record.</p>`;
    $('cf-records-summary').textContent = national
      ? `${DATA.conference.name} teams in the national record lists · ${lists.reduce((n, l) => n + l.rows.length, 0)} entries · records through ${book.season}.`
      : `${DATA.conference.name} records · records through ${book.season}.`;
  }

  // CP-14: draft boards for the selected season (Team page draft loader), plus future-pick ownership.
  function renderDrafts(season, year) {
    const boards = season?.drafts || [];
    const pick = $('cf-draft-select'), wrap = $('cf-draft-pick'), body = $('cf-draft-table').tBodies[0];
    const previous = pick.value;
    pick.innerHTML = boards.map((b, i) => `<option value="${i}">${esc(b.label)}</option>`).join('');
    wrap.hidden = boards.length < 2;
    wrap.style.display = boards.length < 2 ? 'none' : '';  // .cf-all-controls label sets display, which beats [hidden]
    if (previous && +previous < boards.length) pick.value = previous;
    const board = boards[+pick.value || 0];
    const teams = new Map((season?.teams || []).map(t => [String(t.roster), t]));
    const ord = n => n + (['th', 'st', 'nd', 'rd'][(n % 100 - 20) % 10] || ['th', 'st', 'nd', 'rd'][n % 100] || 'th');
    if (!board) {
      body.innerHTML = '';
      $('cf-draft-table').hidden = true;
      $('cf-draft-summary').textContent = season ? `No draft records for the ${DATA.conference.name} in ${year}.` :
        `The ${DATA.conference.name} has no data for ${year}.`;
    } else {
      $('cf-draft-table').hidden = false;
      let html = '', round = null;
      for (const p of board.picks) {
        if (p.round !== round) { round = p.round; html += `<tr class="cf-draft-round"><th colspan="6" scope="rowgroup">${esc(ord(round))} round</th></tr>`; }
        const team = teams.get(String(p.roster));
        html += `<tr><td class="n">${p.round}.${String(p.pick).padStart(2, '0')}</td>
          <td>${esc(p.player || '—')}${p.note ? ` <span class="cf-note">(${esc(p.note)})</span>` : ''}</td><td><span class="cf-pos">${esc(p.pos || '—')}</span></td>
          <td>${team ? teamMarkup(team) : esc(`Roster ${p.roster}`)}</td><td>${esc(p.nfl || '')}</td><td class="n">${p.overall}</td></tr>`;
      }
      body.innerHTML = html;
      $('cf-draft-summary').textContent = `${DATA.conference.name} · ${year} ${board.label.toLowerCase()} · ${board.picks.length} picks, ${board.rounds} rounds` +
        (board.source === 'sheet' ? ' · from the commissioner’s draft sheets (Sleeper has no records for this draft).' : '.');
    }
    const future = season?.futurePicks;
    const box = $('cf-future-picks');
    if (!future || !future.length) { box.innerHTML = ''; return; }
    const name = roster => teams.get(String(roster))?.team || `Roster ${roster}`;
    const traded = future.filter(f => f.original !== f.owner);
    const seasons = [...new Set(future.map(f => f.season))];
    box.innerHTML = `<h3>Future picks · ${seasons[0]}${seasons.length > 1 ? `–${seasons.at(-1)}` : ''}</h3>
      <p class="cf-note">The ${seasons[0]} rookie draft hasn’t happened yet. Its order is set after the regular season (picks 1–10) and the conference championship (picks 11–12), and isn’t published on this page yet. ${traded.length ? `${traded.length} traded ${traded.length === 1 ? 'pick' : 'picks'}; every other team holds its own.` : 'Every team holds its own picks.'}</p>` +
      (traded.length ? `<div class="cf-table"><table><thead><tr><th>Pick</th><th>Owner</th><th>Original team</th></tr></thead><tbody>${traded.map(f =>
        `<tr><td>${f.season} ${esc(ord(f.round))}</td><td>${teams.get(String(f.owner)) ? teamMarkup(teams.get(String(f.owner))) : esc(name(f.owner))}</td><td>via ${esc(name(f.original))}</td></tr>`).join('')}</tbody></table></div>` : '');
  }

  function renderHistoricalSections() {
    if (!DATA) return;
    renderAllTime(); renderHistory(); renderLegend(); conferenceTrophies(); conferenceChampionshipHistory(); renderRecords();
  }

  async function renderCurrentMatchups(conf, season, request) {
    const box = $('cf-games'), note = $('cf-matchups-note');
    box.innerHTML = '';
    if (!season || +season.year !== +INDEX.currentSeason) {
      renderHistoricalMatchups(season);
      return;
    }
    note.textContent = 'Loading the current Games snapshot…';
    try {
      const ixRes = await fetch('../data/scoreboard/index.json', {cache: 'no-cache'});
      if (!ixRes.ok) throw new Error('Current Games snapshot unavailable.');
      const ix = await ixRes.json();
      if (+ix.season !== +season.year || !Number.isFinite(+ix.week)) throw new Error('No current Games snapshot for this season.');
      const fileRes = await fetch(`../data/scoreboard/${encodeURIComponent(season.year)}/week-${String(ix.week).padStart(2, '0')}.json`, {cache: 'no-cache'});
      if (!fileRes.ok) throw new Error(`No published matchup snapshot for week ${ix.week}.`);
      const snapshot = await fileRes.json();
      if (request !== renderToken) return;
      const roster = new Map((season.teams || []).map(t => [`${t.leagueId}|${t.roster}`, t]));
      const conferenceIds = new Set((season.teams || []).map(t => String(t.leagueId)));
      const relevant = side => conferenceIds.has(String(side.LeagueID)) && roster.has(`${side.LeagueID}|${side.RosterID}`);
      const games = [];
      if (snapshot.event === 'postseason') {
        for (const g of snapshot.games || []) {
          if (!(g.sides || []).some(relevant)) continue;
          games.push({label: [g.round, g.bowl, g.stage].filter(Boolean).join(' · ') || 'Postseason', sides: g.sides,
            postId: g.id, postseason: true});
        }
      } else if (snapshot.pairs?.length) {
        for (const pair of snapshot.pairs) {
          if (!conferenceIds.has(String(pair.LeagueID))) continue;
          const ids = pair.rosters || [];
          if (ids.length !== 2) continue;
          const row = (snapshot.odds || []).find(o => String(o.LeagueID) === String(pair.LeagueID) &&
            [String(o.RosterID), String(o.OpponentRosterID)].sort().join('|') === ids.map(String).sort().join('|'));
          if (!row) continue;
          games.push({label: pair.label || 'Conference Championship', sides: [
            {LeagueID: pair.LeagueID, RosterID: ids[0], Team: row.RosterID === String(ids[0]) ? row.Team : row.OppTeam,
              Proj: row.RosterID === String(ids[0]) ? row.Proj : row.OppProj, WinPct: row.RosterID === String(ids[0]) ? row.WinPct : (100 - Number(row.WinPct))},
            {LeagueID: pair.LeagueID, RosterID: ids[1], Team: row.RosterID === String(ids[1]) ? row.Team : row.OppTeam,
              Proj: row.RosterID === String(ids[1]) ? row.Proj : row.OppProj, WinPct: row.RosterID === String(ids[1]) ? row.WinPct : (100 - Number(row.WinPct))}
          ], leagueId: pair.LeagueID});
        }
      } else {
        const seen = new Set();
        for (const row of snapshot.odds || []) {
          if (!conferenceIds.has(String(row.LeagueID))) continue;
          const pair = [String(row.RosterID), String(row.OpponentRosterID)].sort().join('|');
          const key = `${row.LeagueID}|${pair}`;
          if (seen.has(key)) continue;
          seen.add(key);
          games.push({label: `Week ${ix.week}`, leagueId: row.LeagueID, sides: [
            {LeagueID: row.LeagueID, RosterID: row.RosterID, Team: row.Team, Proj: row.Proj, WinPct: row.WinPct},
            {LeagueID: row.LeagueID, RosterID: row.OpponentRosterID, Team: row.OppTeam, Proj: row.OppProj, WinPct: 100 - Number(row.WinPct)}
          ]});
        }
      }
      let swings = new Map();
      if (!snapshot.event && +snapshot.week === +ix.week) {
        const oddsRes = await fetch('postseason/odds.json', {cache: 'no-cache'});
        if (oddsRes.ok) {
          const odds = await oddsRes.json();
          if (+odds.year === +season.year && +odds.after_week + 1 === +ix.week) {
            swings = new Map((odds.team_swings || []).map(s => [`${s.LeagueID}|${s.RosterID}`, s]));
          }
        }
      }
      if (request !== renderToken) return;
      box.innerHTML = games.map(g => {
        const sides = g.sides || [];
        if (sides.length !== 2) return '';
        const rows = sides.map(s => ({side:s, meta:roster.get(`${s.LeagueID}|${s.RosterID}`),
          win: s.WinPct == null ? null : Number(s.WinPct)}));
        const cards = rows.map(({side,meta,win}) => {
          const id = `${side.LeagueID}|${side.RosterID}`, swing = swings.get(id);
          let swingHtml = '';
          if (swing) {
            const status = swing.status === 'clinched' ? 'Clinched' : swing.status === 'out' ? 'Out' :
              swing.status === 'unavailable' ? 'Unavailable' : swing.status === 'no meaningful swing' ? 'No meaningful swing' :
              `${esc(swing.label)}: ${pct(swing.with_loss)} with a loss → ${pct(swing.with_win)} with a win · +${Math.round(swing.swing * 100)} pts`;
            const tone = swing.status === 'available' ? 'up' : '';
            swingHtml = `<span class="cf-swing-value">Postseason: <span class="${tone}">${status}</span></span>`;
          } else if (!snapshot.event) {
            swingHtml = '<span class="cf-swing-value">Postseason swing unavailable for this matchup snapshot.</span>';
          }
          return {side, meta, win, swingHtml};
        });
        const left = cards[0], right = cards[1];
        const leftSide = {...left.side, team:left.side.Team || left.meta?.team};
        const rightSide = {...right.side, team:right.side.Team || right.meta?.team};
        const scoreLeft = left.side.Score ?? null, scoreRight = right.side.Score ?? null;
        const link = g.postseason ? `scoreboard.html?${new URLSearchParams({season:season.year,week:ix.week,post:g.postId,overview:g.leagueId || ''})}` :
          `scoreboard.html?${new URLSearchParams({season:season.year,week:ix.week,...(g.leagueId ? {league:g.leagueId} : {})})}`;
        return `<article class="cf-game"><div class="cf-game-head"><span>${esc(g.label)}</span><span>${snapshot.event === 'postseason' ? 'Postseason' : snapshot.event === 'CCG' ? 'Championship week' : `Week ${ix.week}`}</span></div>
          <div class="cf-game-sides">${gameSide(leftSide,left.meta,scoreLeft,left.side.Proj,left.win)}<span class="cf-game-mid">vs.</span>${gameSide(rightSide,right.meta,scoreRight,right.side.Proj,right.win)}</div>
          ${left.swingHtml || right.swingHtml ? `<div class="cf-swing">${left.swingHtml}${right.swingHtml}</div>` : ''}<a class="cf-game-link" href="${esc(link)}">Open in Games</a></article>`;
      }).join('');
      note.textContent = games.length ? `Week ${ix.week} · ${snapshot.event === 'postseason' ? 'published postseason games, including cross-conference opponents' : snapshot.event === 'CCG' ? 'conference championship matchups' : 'current Games snapshot'}. Pregame projections link to the live Games page.${snapshot.event ? ' Conditional postseason swings are unavailable for CCG/postseason games; prior regular-season estimates are not carried forward.' : ''}` :
        `No current or upcoming matchups for ${conf.name} are published for week ${ix.week}.`;
    } catch (error) {
      if (request !== renderToken) return;
      note.textContent = error.message;
    }
  }

  function render(confSlug, requestedYear) {
    const request = ++renderToken;
    const conf = INDEX.conferences.find(c => c.slug === confSlug) || conferenceForDefault();
    const path = `data/conferences/${encodeURIComponent(conf.slug)}.json`;
    fetch(path, {cache: 'no-cache'}).then(response => {
      if (!response.ok) throw new Error(`Could not load ${conf.name} data (${response.status}).`);
      return response.json();
    }).then(data => {
      if (request !== renderToken) return;
      DATA = data;
      const season = data.seasons.find(s => s.year === +requestedYear);
      renderConferenceOptions(conf);
      renderSeasonOptions(+requestedYear);
      $('cf-conference').value = conf.slug;
      $('cf-name').textContent = conf.name;
      const memberCount = season ? season.members : (+requestedYear === INDEX.currentSeason ? conf.currentMembers : null);
      const membership = memberCount == null ? '— teams' : `${memberCount} ${memberCount === 1 ? 'team' : 'teams'}`;
      $('cf-eyebrow').textContent = `${membership} · ${requestedYear}`;
      const seasonSummary = season ? `${season.members} ${season.members === 1 ? 'member' : 'members'}` :
        (+requestedYear === INDEX.currentSeason && conf.currentMembers != null ? `${conf.currentMembers} members · standings not posted yet` : 'No standings data');
      $('cf-summary').innerHTML = `<span>${seasonSummary}</span>` +
        (conf.nationalTitles ? `<span>${conf.nationalTitles} national ${conf.nationalTitles === 1 ? 'championship' : 'championships'}</span>` : '');
      $('cf-head').style.setProperty('--cf-bg', conf.bg || '#14213a');
      $('cf-head').style.setProperty('--cf-ink', conf.ink || '#ffffff');
      const logo = $('cf-logo');
      logo.hidden = !conf.logo;
      logo.src = conf.logo || '';
      logo.alt = conf.logo ? `${conf.name} logo` : '';
      $('cf-standings-note').textContent = season ? `Regular-season standings · ${season.year}. These remain available during and after postseason.` :
        (conf.knownSeasons.includes(+requestedYear) ? `The ${conf.name} competed in ${requestedYear}, but standings are unavailable in the published source data.` : `The ${conf.name} was not an NCAA 180 conference in ${requestedYear}.`);
      renderTable(season);
      renderCurrentMatchups(conf, season, request);
      renderActivity(season);
      renderActiveEvents(season);
      renderHistoricalSections();
      renderHeadToHead();
      renderInterconference();
      renderDrafts(season, +requestedYear);
      $('cf-page').hidden = false;
      $('cf-error').hidden = true;
      updateUrl(conf, requestedYear);
      document.body.dataset.ready = '1';
    }).catch(error => {
      if (request !== renderToken) return;
      $('cf-error').textContent = error.message;
      $('cf-error').hidden = false;
      document.body.dataset.ready = '1';
    });
  }

  function renderActivity(season) {
    const summary = season && season.activity;
    const notes = $('cf-activity-note'), cards = $('cf-activity-summary');
    const body = $('cf-activity-table').tBodies[0];
    if (!season) {
      notes.textContent = `No team standings to associate with activity for ${$('cf-season').value}.`;
      cards.innerHTML = ''; body.innerHTML = ''; return;
    }
    if (!summary || summary.coverage !== 'available') {
      notes.textContent = 'Conference transaction data is unavailable for this season; zero totals are not inferred.';
      cards.innerHTML = '';
    } else {
      notes.textContent = 'Conference cumulative raw totals. Ranks compare conferences with reported data for the same season; the denominator can be smaller than total conference count. Lineup changes also show a per-team average.';
      const ordinal = n => `${n}${n % 100 >= 11 && n % 100 <= 13 ? 'th' : ({1:'st',2:'nd',3:'rd'}[n % 10] || 'th')}`;
      cards.innerHTML = [['Completed trades','trades'],['Transaction events','transactions'],['Waiver acquisitions','waiverAdds'],['Free-agent acquisitions','freeAgentAdds']]
        .map(([label,key]) => `<span><strong>${label}:</strong> ${fmt(summary[key])} · ${ordinal(summary[key+'Rank'].rank)}/${summary[key+'Rank'].denominator}</span>`).join('');
      if (summary.lineupChanges != null && summary.lineupChangesRank) {
        cards.innerHTML += `<span><strong>Lineup slot changes:</strong> ${fmt(summary.lineupChanges)} · ${ordinal(summary.lineupChangesRank.rank)}/${summary.lineupChangesRank.denominator} <small>(raw total; ${fmt(summary.lineupChangesPerTeam)} per team)</small></span>`;
      }
    }
    const teams = season.teams.slice().sort((a, b) => {
      const av = activitySortKey === 'team' ? a.team : (a.activity || {})[activitySortKey];
      const bv = activitySortKey === 'team' ? b.team : (b.activity || {})[activitySortKey];
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      if (typeof av === 'number' && typeof bv === 'number') return (av - bv) * activitySortDirection;
      return String(av).localeCompare(String(bv), undefined, {numeric:true}) * activitySortDirection;
    });
    body.innerHTML = teams.map(team => {
      const a = team.activity || {};
      const transactionAvailable = summary && summary.coverage === 'available' && a.transactionCoverage !== 'unavailable';
      const lineupAvailable = a.lineupCoverage === 'available';
      const display = (value, available) => available ? fmt(value) : '—';
      return `<tr><td>${teamMarkup(team)}</td><td class="n">${display(a.trades,transactionAvailable)}</td>
        <td class="n">${display(a.transactions,transactionAvailable)}</td><td class="n">${display(a.waiverAdds,transactionAvailable)}</td>
        <td class="n">${display(a.freeAgentAdds,transactionAvailable)}</td><td class="n">${display(a.lineupChanges,lineupAvailable)}</td>
        <td>${display(a.lineupChangeWeeks,lineupAvailable)}</td><td>${a.lastLineupChangeWeek == null ? (lineupAvailable ? 'No change observed' : '—') : `Week ${esc(a.lastLineupChangeWeek)}`}</td>
        <td>${a.lastTransactionWeek == null ? (transactionAvailable ? 'None recorded' : '—') : `Week ${esc(a.lastTransactionWeek)}`}</td></tr>`;
    }).join('');
    document.querySelectorAll('#cf-activity-table th').forEach(th => {
      th.setAttribute('aria-sort', th.dataset.sort === activitySortKey ? (activitySortDirection > 0 ? 'ascending' : 'descending') : 'none');
    });
  }


  document.querySelectorAll('#cf-table th button').forEach(button => button.addEventListener('click', () => {
    const key = button.closest('th').dataset.sort;
    sortDirection = key === sortKey ? -sortDirection : (key === 'team' ? 1 : -1);
    sortKey = key;
    const season = DATA && DATA.seasons.find(s => s.year === +$('cf-season').value);
    renderTable(season);
  }));
  document.querySelectorAll('#cf-activity-table th button').forEach(button => button.addEventListener('click', () => {
    const key = button.closest('th').dataset.sort;
    activitySortDirection = key === activitySortKey ? -activitySortDirection : (key === 'team' ? 1 : -1);
    activitySortKey = key;
    const season = DATA && DATA.seasons.find(s => s.year === +$('cf-season').value);
    renderActivity(season);
  }));
  document.querySelectorAll('#cf-all-table th button').forEach(button => button.addEventListener('click', () => {
    const key=button.closest('th').dataset.sort;
    allTimeSortDirection=key===allTimeSortKey?-allTimeSortDirection:(key==='team'?1:-1);
    allTimeSortKey=key; renderAllTime();
  }));
  ['cf-all-start','cf-all-end'].forEach(id=>$(id).addEventListener('change',renderAllTime));
  document.querySelectorAll('.cf-legend-views button').forEach(b => b.addEventListener('click', () => { legendView = b.dataset.view; renderLegend(); }));
  for (const id of ['cf-h2h-kind', 'cf-h2h-start', 'cf-h2h-end']) {
    $(id).addEventListener('change', () => { if (DATA) renderHeadToHead(); });
  }
  document.querySelectorAll('[data-records]').forEach(b => b.addEventListener('click', () => { recordsView = b.dataset.records; if (DATA) renderRecords(); }));
  for (const id of ['cf-ic-kind', 'cf-ic-start', 'cf-ic-end']) {
    $(id).addEventListener('change', () => { if (DATA) renderInterconference(); });
  }
  document.querySelectorAll('#cf-ic-table th[data-sort] button').forEach(button => button.addEventListener('click', () => {
    const key = button.parentElement.dataset.sort;
    icSortDirection = key === icSortKey ? -icSortDirection : (key === 'name' ? 1 : -1);
    icSortKey = key;
    if (DATA) renderInterconference();
  }));
  $('cf-ccg-season').addEventListener('change',conferenceChampionshipHistory);
  $('cf-conference').addEventListener('change', () => render($('cf-conference').value, +$('cf-season').value));
  $('cf-season').addEventListener('change', () => render($('cf-conference').value, +$('cf-season').value));

  fetch(indexUrl, {cache: 'no-cache'}).then(response => {
    if (!response.ok) throw new Error(`Could not load Conference index (${response.status}).`);
    return response.json();
  }).then(index => {
    INDEX = index;
    initAllTimeFilters();
    for (const id of ['cf-h2h-start', 'cf-h2h-end', 'cf-ic-start', 'cf-ic-end']) {
      $(id).innerHTML = '<option value="">All</option>' + INDEX.seasons.map(year => `<option value="${year}">${year}</option>`).join('');
    }
    try { trophyPoints = JSON.parse($('cf-trophy-points').textContent || '{}'); } catch (_) { trophyPoints = {}; }
    myTeam = storedMyTeam();
    const conf = conferenceForDefault();
    const year = INDEX.seasons.includes(+params.get('season')) ? +params.get('season') : INDEX.currentSeason;
    render(conf.slug, year);
    const cupLoad = fetch('data/conference-cup.json', {cache: 'no-cache'}).then(r => r.ok ? r.json() : {}).then(d => { CUP_ANNUAL = d.annual || {}; CUP_PRESTIGE = d.prestige || {}; }).catch(() => { CUP_ANNUAL = {}; CUP_PRESTIGE = {}; });
    if (window.NCAATrophy) Promise.all([NCAATrophy.load('../').then(()=>NCAATrophy.ledger('../')), cupLoad]).then(([rows])=>{
      TROPHIES=rows; renderHistoricalSections();
    }).catch(()=>{ TROPHIES=[]; renderHistoricalSections(); });
  }).catch(error => {
    $('cf-error').textContent = error.message;
    $('cf-error').hidden = false;
    document.body.dataset.ready = '1';
  });
})();
