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

  document.querySelectorAll('#cf-table th button').forEach(button => button.addEventListener('click', () => {
    const key = button.closest('th').dataset.sort;
    sortDirection = key === sortKey ? -sortDirection : (key === 'team' ? 1 : -1);
    sortKey = key;
    const season = DATA && DATA.seasons.find(s => s.year === +$('cf-season').value);
    renderTable(season);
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
