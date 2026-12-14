// Task 5.40: Postseason page live layer model (fade strengths, score block states).
const test = require('node:test');
const assert = require('node:assert');
const M = require('../reports/assets/postseason-live.js');

const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} != ${b}`);

test('strength = chance / leading chance (50/50 is full colour for both)', () => {
  assert.deepStrictEqual(M.strengths([50, 50]), [1, 1]);
  const s = M.strengths([40, 60]); near(s[0], 2 / 3); near(s[1], 1);
  const t = M.strengths([20, 80]); near(t[0], 0.25);
  const u = M.strengths([5, 95]); near(u[0], 5 / 95);
});

test('NIT group: co-leaders stay full colour, the rest fade against the leader', () => {
  const s = M.strengths([40, 40, 15, 5]);
  assert.deepStrictEqual(s.slice(0, 2), [1, 1]);
  near(s[2], 15 / 40); near(s[3], 5 / 40);
});

test('unknown chances never fade', () => {
  assert.strictEqual(M.strengths(null), null);
  assert.deepStrictEqual(M.strengths([null, 50]), [null, null]);
});

test('fade never goes past the eliminated look', () => {
  const dim = [0.35, 0.6];
  assert.strictEqual(M.fade(1, dim), null);
  assert.strictEqual(M.fade(null, dim), null);
  const zero = M.fade(0, dim); near(zero.opacity, 0.35); near(zero.gray, 0.6);
  const neg = M.fade(-3, dim); near(neg.opacity, 0.35); near(neg.gray, 0.6);
  const half = M.fade(0.45, dim); near(half.opacity, 0.675); near(half.gray, 0.3);
});

const keys = ['A|1', 'B|2'];
const model = (a, b, extra) => ({started: true, final: false, group: false, models: [{actual: a}, {actual: b}], proj: [140.04, 120.56], ...extra});

test('pregame: Tuesday projection labelled PROJ, no fade', () => {
  const v = M.view(keys, {started: false}, [131.24, 118]);
  assert.strictEqual(v.state, 'pre');
  assert.deepStrictEqual(v.sides['A|1'], {top: '131.2', bottom: 'PROJ', strength: null});
});

test('live: points on top, live projection under, underdog faded by ratio', () => {
  const v = M.view(keys, model(61.5, 40.25, {probability: 80}), [130, 120]);
  assert.strictEqual(v.state, 'live');
  assert.strictEqual(v.sides['A|1'].top, '61.50');
  assert.strictEqual(v.sides['A|1'].bottom, 'PROJ 140.0');
  assert.strictEqual(v.sides['A|1'].strength, 1);
  near(v.sides['B|2'].strength, 0.25);
});

test('live with missing stats: no chance, no fade', () => {
  const v = M.view(keys, model(10, 12, {probability: null}), [130, 120]);
  assert.strictEqual(v.sides['A|1'].strength, null);
});

test('all starters done but unsettled: score only, loser at the eliminated floor', () => {
  const v = M.view(keys, model(150.1, 140, {final: true, probability: 55}), [130, 120]);
  assert.strictEqual(v.state, 'done');
  assert.strictEqual(v.sides['A|1'].bottom, '');
  assert.strictEqual(v.sides['A|1'].strength, 1);
  assert.strictEqual(v.sides['B|2'].strength, 0);
});

test('NIT group live: leader marked, chances from the group model', () => {
  const k = ['A|1', 'B|2', 'C|3'];
  const s = {started: true, final: false, group: true, chances: [60, 30, 10],
    models: [{actual: 50}, {actual: 70}, {actual: 20}], proj: [120, 118, 90]};
  const v = M.view(k, s, [120, 118, 90]);
  assert.strictEqual(v.sides['B|2'].lead, true);
  assert.strictEqual(v.sides['A|1'].lead, false);
  near(v.sides['C|3'].strength, 10 / 60);
});

test('live fade has a full-colour zone and smoothstep ramp for pairs and groups', () => {
  const dim = [0.35, 0.6];
  const fades = chances => M.strengths(chances).map(k => M.fade(k, dim));
  for (const pair of [[50, 50], [54, 46]]) assert.deepStrictEqual(fades(pair), [null, null]);
  const partial = fades([30, 70])[0];
  assert.ok(partial.opacity > dim[0] && partial.opacity < 1);
  assert.ok(partial.gray > 0 && partial.gray < dim[1]);
  assert.deepStrictEqual(fades([5, 95])[0], M.fade(0, dim));
  const group = fades([40, 32, 24, 4]);
  assert.strictEqual(group[1], null);
  assert.deepStrictEqual(group[3], M.fade(0, dim));
  near(M.fade(0.625, dim).share, 0.15625);
  near(M.fade(0.6, dim, 0.2, 0.7).share, 0.104);
});
