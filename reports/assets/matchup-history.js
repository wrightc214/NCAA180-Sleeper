/* Shared meeting reader for the team page and single-game scoreboard. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.NCAA180History = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  function meetings(team, opponent) {
    const series = team.h2h?.find(x => x.key === opponent);
    return (series?.meetings || []).map(([si, gi, pi]) => {
      const season = team.seasons[si], game = season.games[gi], pair = game.pairs?.[pi];
      return {year: season.year, week: game.w, kind: game.kind, event: game.event, id: game.id,
        label: game.label || `Week ${game.w}`, pf: game.pf, pa: pair?.pa ?? game.pa,
        result: pair?.res ?? game.res, manager: game.manager || 'Orphan',
        opponentManager: pair?.manager || game.opp_manager || 'Orphan', link: game.link};
    }).sort((a, b) => b.year - a.year || b.week - a.week || String(b.id || '').localeCompare(String(a.id || '')));
  }

  const counts = games => games.reduce((r, g) => {
    r[g.result.toLowerCase()]++;
    return r;
  }, {w: 0, l: 0, t: 0});

  const record = ({w, l, t}, dash = '–') => [w, l, ...(t ? [t] : [])].join(dash);

  function streaks(games) {
    const longest = {W: 0, L: 0};
    let prev, run = 0;
    for (const {result} of games) {
      run = result === prev ? run + 1 : 1;
      if (result !== 'T') longest[result] = Math.max(longest[result], run);
      prev = result;
    }
    const [last] = games;
    let current = 0;
    if (last && last.result !== 'T') {
      while (current < games.length && games[current].result === last.result) current++;
    }
    return {longest, current};
  }

  function seriesLine(all, {year, week, event, id, final, names}) {
    const current = g => g.year === year && g.week === week && (
      id ? g.id === id : event ? g.event === event : g.kind === 'reg');
    const included = final && all.some(current);
    const games = all.filter(g => g.year < year || (g.year === year && g.week < week) || (included && current(g)));
    if (!games.length) return 'First meeting';
    const {w, l, t} = counts(games);
    const lead = w >= l ? names[0] : names[1];
    const score = record({w: Math.max(w, l), l: Math.min(w, l), t});
    const leadText = w === l ? `Series ${included ? 'now ' : ''}tied ${score}`
      : `${lead} ${included ? 'now ' : ''}leads ${score}`;
    const {current: winRun} = streaks(games);
    const last = games[0], lastWinner = names[last.result === 'W' ? 0 : 1];
    return [
      leadText + (included ? '' : ' entering this game'),
      winRun >= 2 ? `${lastWinner} has won the last ${winRun}` : '',
      `last met ${last.year}, ${last.result} ${last.pf.toFixed(1)}–${last.pa.toFixed(1)}`,
    ].filter(Boolean).join(' · ');
  }

  return {counts, meetings, record, seriesLine, streaks};
});
