const {test} = require('node:test');
const assert = require('node:assert/strict');
const H = require('../reports/assets/matchup-history.js');

const target = {year: 2026, week: 13, id: '2026-playoff-1', names: ['Iowa', 'Army']};
const meeting = (year, week, result, fields = {}) => ({
  year, week, kind: 'reg', result, pf: result === 'W' ? 132.4 : 118, pa: result === 'L' ? 132.4 : 118, ...fields,
});

test('first meeting, a tied series and a lead with ties', () => {
  assert.equal(H.seriesLine([], target), 'First meeting');
  assert.match(H.seriesLine([meeting(2025, 4, 'W'), meeting(2024, 4, 'L')], target),
    /^Series tied 1–1 entering this game · last met 2025, W 132.4–118.0$/);
  assert.match(H.seriesLine([meeting(2025, 11, 'T'), meeting(2024, 11, 'L')], target),
    /^Army leads 1–0–1 entering this game · last met 2025, T 118.0–118.0$/);
});

test('a finals-page series includes only the matching final once it is recorded', () => {
  const older = [meeting(2025, 13, 'L', {event: 'NIT'}), meeting(2024, 4, 'L')];
  const current = [
    meeting(2026, 14, 'W', {id: 'later'}), meeting(2026, 13, 'W', {id: 'other-group'}),
    meeting(2026, 13, 'W', {id: target.id}), ...older,
  ];
  assert.match(H.seriesLine(current, target), /Army leads 2–0 entering this game · Army has won the last 2/);
  assert.match(H.seriesLine(current.slice(0, 2).concat(older), {...target, final: true}), /entering this game/);
  const final = H.seriesLine(current, {...target, final: true});
  assert.match(final, /^Army now leads 2–1 · last met 2026, W 132.4–118.0$/);
  assert.doesNotMatch(final, /last [12] ·/);
});

test('meeting references expose both managers and chronological results, including NIT pairs', () => {
  const d = {seasons: [{year: 2025, games: [
    {w: 1, kind: 'reg', pf: 120, pa: 119, res: 'W', manager: 'CW'},
    {w: 13, kind: 'post', event: 'NIT', label: 'NIT Opening Groups · Group I', pf: 130,
      pairs: [{key: 'A|1', pa: 120, res: 'W', manager: 'Other'}], manager: 'Orphan'},
  ]}], h2h: [{key: 'A|1', meetings: [[0, 0], [0, 1, 0]]}]};
  const result = H.meetings(d, 'A|1');
  assert.deepEqual(result.map(g => [g.week, g.pf, g.pa, g.result, g.manager, g.opponentManager]), [
    [13, 130, 120, 'W', 'Orphan', 'Other'], [1, 120, 119, 'W', 'CW', 'Orphan'],
  ]);
  assert.equal(result[0].label, 'NIT Opening Groups · Group I');
  assert.deepEqual(H.streaks(result), {longest: {W: 2, L: 0}, current: 2});
});
