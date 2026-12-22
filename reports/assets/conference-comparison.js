/* conference-comparison.js -- national Conference Comparison hub (CP-15, task 5.29.12).
 * Reads data/conferences/index.json -> comparison (scripts/conference_pages.py) and data/conference-cup.json.
 * Volume vs normalized views; no composite score. Hidden-dev until publication is approved. */
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const num = (v, d = 0) => v == null || !Number.isFinite(+v) ? '—' : (+v).toLocaleString('en-US', {minimumFractionDigits: d, maximumFractionDigits: d});
  let INDEX = null, CUP = {annual: {}, prestige: {}}, view = 'volume', sortKey = 'nationalTitles', sortDir = -1;

  // Count columns: summed over seasons; in the rate view, per 100 team-seasons. Rate columns never change.
  const COLUMNS = [
    {key: 'teamSeasons', label: 'Team-seasons', count: false},
    {key: 'nationalTitles', label: 'National titles', count: true},
    {key: 'nitTitles', label: 'NIT titles', count: true},
    {key: 'titleGame', label: 'Title games', count: true},
    {key: 'finalFour', label: 'Final Fours', count: true},
    {key: 'playoffTeams', label: 'Playoff teams', count: true},
    {key: 'bowlWins', label: 'Bowl wins', count: true},
    {key: 'icRecord', label: 'Interconf. postseason', sub: 'record', sort: 'icPct'},
    {key: 'icPct', label: 'Interconf. win %', sub: 'rate', fmt: v => v == null ? '—' : (v * 100).toFixed(1) + '%'},
    {key: 'top25', label: 'Final Top 25 teams', count: true},
    {key: 'pf', label: 'Points', count: true, volumeOnly: true, digits: 0},
    {key: 'ppg', label: 'Std. PPG', sub: 'rate', fmt: v => num(v, 2)},
    {key: 'legend', label: 'Legend Score', count: true, digits: 0},
    {key: 'txPerTeam', label: 'Transactions per team', sub: 'rate', fmt: v => num(v, 1)},
    {key: 'cupWins', label: 'Cup wins', count: true},
    {key: 'prestige', label: 'Prestige', sub: 'latest grade', sort: 'prestigeRank'},
  ];
  const COUNTS = ['nationalTitles', 'nitTitles', 'titleGame', 'finalFour', 'playoffTeams', 'bowlWins', 'top25', 'pf', 'legend', 'cupWins'];

  function aggregate(conf, years) {
    const row = {conf, teamSeasons: 0, seasons: 0, games: 0, icWins: 0, icLosses: 0, txTeams: 0, transactions: 0, missing: {}};
    COUNTS.forEach(k => { row[k] = 0; });
    for (const year of years) {
      const s = conf.seasons[year];
      if (!s) continue;
      row.seasons++;
      row.teamSeasons += s.members || 0;
      for (const k of ['nationalTitles', 'nitTitles', 'titleGame', 'finalFour', 'playoffTeams', 'bowlWins', 'top25', 'legend']) {
        if (s[k] == null) { row.missing[k] = true; continue; }
        row[k] += s[k];
      }
      if (s.pf != null) { row.pf += s.pf; row.games += s.games; } else row.missing.pf = true;
      if (s.icWins != null) { row.icWins += s.icWins; row.icLosses += s.icLosses; } else row.missing.ic = true;
      if (s.transactions != null) { row.transactions += s.transactions; row.txTeams += s.members || 0; }
      const cup = CUP.annual[year];
      if (cup && !cup.provisional && (cup.rows || []).some(r => r.rank === 1 && r.conference === conf.name)) row.cupWins++;
    }
    row.icPct = row.icWins + row.icLosses ? row.icWins / (row.icWins + row.icLosses) : null;
    row.icRecord = row.icWins + row.icLosses ? `${row.icWins}-${row.icLosses}` : '—';
    row.ppg = row.games ? row.pf / row.games : null;
    row.txPerTeam = row.txTeams ? row.transactions / row.txTeams : null;
    const done = years.filter(y => CUP.prestige[y] && conf.seasons[y]).sort((a, b) => b - a)[0];
    const grade = done ? CUP.prestige[done].find(r => r.conference === conf.name) : null;
    row.prestige = grade ? `${grade.grade} · ${grade.rank} of ${CUP.prestige[done].length}` : '—';
    row.prestigeRank = grade ? -grade.rank : null;
    return row;
  }

  function value(row, col) {
    if (!col.count) return row[col.key];
    if (view === 'rate') return row.teamSeasons ? row[col.key] * 100 / row.teamSeasons : null;
    return row[col.key];
  }

  function render() {
    const season = $('cc-season').value;
    const years = season ? [+season] : INDEX.seasons;
    const conferences = INDEX.comparison.filter(c => $('cc-retired').checked || c.active)
      .filter(c => years.some(y => c.seasons[y]));
    const rows = conferences.map(c => aggregate(c, years));
    const cols = COLUMNS.filter(c => !(view === 'rate' && c.volumeOnly));
    const sortCol = cols.find(c => (c.sort || c.key) === sortKey) ? sortKey : 'nationalTitles';
    rows.sort((a, b) => {
      const col = cols.find(c => (c.sort || c.key) === sortCol);
      const av = col && !col.sort ? value(a, col) : a[sortCol], bv = col && !col.sort ? value(b, col) : b[sortCol];
      return ((av ?? -Infinity) - (bv ?? -Infinity)) * sortDir || a.conf.name.localeCompare(b.conf.name);
    });
    const head = $('cc-table').tHead.rows[0];
    head.innerHTML = `<th data-sort="name"><button type="button">Conference</button></th>` + cols.map(c => {
      const sub = c.sub || (c.count ? (view === 'rate' ? 'per 100 team-seasons' : 'total') : '');
      return `<th class="n" data-sort="${c.sort || c.key}"><button type="button">${esc(c.label)}</button>${sub ? `<small>${esc(sub)}</small>` : ''}</th>`;
    }).join('');
    head.querySelectorAll('th').forEach(th => th.setAttribute('aria-sort', th.dataset.sort === sortCol ? (sortDir > 0 ? 'ascending' : 'descending') : 'none'));
    const missingKey = c => c.key === 'icRecord' || c.key === 'icPct' ? 'ic' : c.key;
    $('cc-table').tBodies[0].innerHTML = rows.map(r => {
      const conf = r.conf;
      const logo = conf.logo ? `<img src="${esc(conf.logo)}" alt="" loading="lazy">` : '';
      const href = `conference.html?${new URLSearchParams({conference: conf.slug, ...(season ? {season} : {})})}`;
      return `<tr><td><a href="${href}" class="cc-conf">${logo}<span>${esc(conf.name)}${conf.active ? '' : ' <span class="cc-retired">retired</span>'}</span></a></td>` +
        cols.map(c => {
          let v = value(r, c);
          let text = c.fmt ? c.fmt(v) : (typeof v === 'string' ? esc(v) : num(v, c.count && view === 'rate' ? 1 : (c.digits ?? 0)));
          if (r.missing[missingKey(c)] && text !== '—') text += '*';
          return `<td class="n">${text}</td>`;
        }).join('') + '</tr>';
    }).join('');
    const missingYears = years.filter(y => INDEX.comparison.some(c => c.seasons[y] && c.seasons[y].nationalTitles == null));
    const live = years.filter(y => INDEX.comparison.some(c => c.seasons[y]?.inProgress));
    const notes = [`${rows.length} conferences · ${season || `${years[0]}–${years.at(-1)}`} · ${view === 'rate' ? 'per 100 team-seasons' : 'totals'}.`];
    if (missingYears.length) notes.push(`* No published postseason results for ${missingYears.join(', ')}; those seasons are left out of postseason counts.`);
    if (live.length) notes.push(`${live.join(', ')} is in progress: postseason counts include only completed games, and its Cup season isn't counted until complete.`);
    $('cc-note').textContent = notes.join(' ');
    $('cc-summary').textContent = `${INDEX.comparison.filter(c => c.active).length} active conferences · seasons ${INDEX.seasons[0]}–${INDEX.seasons.at(-1)}`;
  }

  $('cc-season').addEventListener('change', render);
  $('cc-retired').addEventListener('change', render);
  document.querySelectorAll('.cc-views button').forEach(b => b.addEventListener('click', () => {
    view = b.dataset.view;
    document.querySelectorAll('.cc-views button').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
    render();
  }));
  $('cc-table').tHead.addEventListener('click', e => {
    const th = e.target.closest('th[data-sort]');
    if (!th) return;
    sortDir = th.dataset.sort === sortKey ? -sortDir : (th.dataset.sort === 'name' ? 1 : -1);
    sortKey = th.dataset.sort;
    render();
  });

  Promise.all([
    fetch('data/conferences/index.json', {cache: 'no-cache'}).then(r => { if (!r.ok) throw new Error(`Could not load the Conference index (${r.status}).`); return r.json(); }),
    fetch('data/conference-cup.json', {cache: 'no-cache'}).then(r => r.ok ? r.json() : {}).catch(() => ({})),
  ]).then(([index, cup]) => {
    INDEX = index;
    CUP = {annual: cup.annual || {}, prestige: cup.prestige || {}};
    $('cc-season').insertAdjacentHTML('beforeend', INDEX.seasons.slice().reverse().map(y => `<option value="${y}">${y}</option>`).join(''));
    render();
    document.body.dataset.ready = '1';
  }).catch(error => {
    $('cf-error').textContent = error.message;
    $('cf-error').hidden = false;
    document.body.dataset.ready = '1';
  });
})();
