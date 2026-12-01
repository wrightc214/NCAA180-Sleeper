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

  function teamMarkup(team) {
    const isMine = myTeam && myTeam.short.toLowerCase() === DATA.conference.name.toLowerCase() && myTeam.roster === String(team.roster);
    const logo = team.logo ? `<img src="${esc(team.logo)}" alt="" loading="lazy">` : '';
    const style = `--team-bg:${esc(team.bg || '#14213a')};--team-ink:${esc(team.ink || '#ffffff')}`;
    const label = `<span class="cf-team${isMine ? ' is-mine' : ''}" style="${style}"${isMine ? ' aria-label="My Team"' : ''}>${logo}<a href="${esc(team.href)}">${esc(team.team)}</a>${isMine ? '<span class="sr-only">My Team</span>' : ''}</span>`;
    return label;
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
  $('cf-conference').addEventListener('change', () => render($('cf-conference').value, +$('cf-season').value));
  $('cf-season').addEventListener('change', () => render($('cf-conference').value, +$('cf-season').value));

  fetch(indexUrl, {cache: 'no-cache'}).then(response => {
    if (!response.ok) throw new Error(`Could not load Conference index (${response.status}).`);
    return response.json();
  }).then(index => {
    INDEX = index;
    myTeam = storedMyTeam();
    const conf = conferenceForDefault();
    const year = INDEX.seasons.includes(+params.get('season')) ? +params.get('season') : INDEX.currentSeason;
    render(conf.slug, year);
  }).catch(error => {
    $('cf-error').textContent = error.message;
    $('cf-error').hidden = false;
    document.body.dataset.ready = '1';
  });
})();
