/* Scheduler Worker (task 5.30b.1): due jobs + dispatch payloads at sample instants, and no secret in any log.
 * Run: node --test tests/scheduler-worker.test.js */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');

const load = (f) => import(pathToFileURL(path.join(__dirname, '..', 'worker-scheduler', 'src', f)).href);
const at = (iso) => Date.parse(iso);
const API = 'https://api.github.com/repos/wrightc214/NCAA180-Sleeper/actions/workflows/';

test('schedule config is valid', async () => {
  const S = await load('schedule.js');
  assert.deepEqual(S.validateRules(), []);
});

test('Eastern time, incl. both DST changes', async () => {
  const S = await load('schedule.js');
  assert.equal(S.easternParts(at('2026-12-08T14:30:00Z')).label, 'Tue 2026-12-08 09:30 ET');  // EST
  assert.equal(S.easternParts(at('2026-10-29T23:00:00Z')).label, 'Thu 2026-10-29 19:00 ET');  // EDT
  assert.equal(S.easternParts(at('2026-11-01T17:30:00Z')).label, 'Sun 2026-11-01 12:30 ET');  // EST from Nov 1
  assert.equal(S.easternParts(at('2027-03-14T11:45:00Z')).label, 'Sun 2027-03-14 07:45 ET'); // EDT from Mar 14
});

test('due jobs at sample instants', async () => {
  const S = await load('schedule.js');
  const due = (iso) => S.dueJobs(at(iso));
  // Tuesday weekly run (EST): 4:30 am ET = the 09:30 UTC backup cron; every 2 h after that.
  assert.deepEqual(due('2026-12-08T09:30:00Z'), ['weekly']);   // Tue 4:30 am ET
  assert.deepEqual(due('2026-12-08T14:30:00Z'), []);           // Tue 9:30 am ET: not a slot
  assert.deepEqual(due('2026-12-08T15:30:00Z'), ['weekly']);   // Tue 10:30 am ET
  assert.deepEqual(due('2026-12-09T01:30:00Z'), ['weekly']);   // Tue 8:30 pm ET (Wed 01:30 UTC cron)
  assert.deepEqual(due('2026-12-09T19:30:00Z'), ['weekly']);   // Wed 2:30 pm ET, last one
  assert.deepEqual(due('2026-12-09T21:30:00Z'), []);           // Wed 4:30 pm ET
  // Wednesday Sleeper posts.
  assert.deepEqual(due('2026-12-09T17:00:00Z'), ['sleeper']);  // Wed 12:00 pm ET
  assert.deepEqual(due('2026-12-09T21:00:00Z'), ['sleeper']);  // Wed 4:00 pm ET
  // Monday night, every 5 minutes; a tick a few seconds late still counts.
  assert.deepEqual(due('2026-12-08T02:05:00Z'), ['live']);     // Mon 9:05 pm ET
  assert.deepEqual(due('2026-12-08T02:05:04Z'), ['live']);
  assert.deepEqual(due('2026-12-08T04:45:00Z'), ['live', 'notify']); // Mon 11:45 pm ET
  assert.deepEqual(due('2026-12-08T05:00:00Z'), []);           // Tue 12:00 am ET
  // Thursday / Sunday.
  assert.deepEqual(due('2026-12-10T23:30:00Z'), ['players']);         // Thu 6:30 pm ET
  assert.deepEqual(due('2026-12-11T00:00:00Z'), ['live']);            // Thu 7:00 pm ET
  assert.deepEqual(due('2026-12-11T04:45:00Z'), ['live', 'notify']);  // Thu 11:45 pm ET
  assert.deepEqual(due('2026-12-13T12:45:00Z'), ['players']);         // Sun 7:45 am ET
  assert.deepEqual(due('2026-12-13T17:00:00Z'), ['live']);            // Sun 12:00 pm ET
  assert.deepEqual(due('2026-12-13T17:15:00Z'), []);                  // Sun 12:15 pm ET (30-min until 7 pm)
  assert.deepEqual(due('2026-12-13T21:30:00Z'), ['live', 'notify']);  // Sun 4:30 pm ET
  assert.deepEqual(due('2026-12-14T00:15:00Z'), ['live']);            // Sun 7:15 pm ET (15-min)
  assert.deepEqual(due('2026-12-14T04:45:00Z'), ['live', 'notify']);  // Sun 11:45 pm ET
  // Dated Saturday game day vs an ordinary Saturday.
  assert.deepEqual(due('2026-12-12T16:30:00Z'), ['players']);         // Sat Dec 12 11:30 am ET
  assert.deepEqual(due('2026-12-12T18:00:00Z'), ['live']);            // Sat Dec 12 1:00 pm ET
  assert.deepEqual(due('2026-12-13T01:00:00Z'), ['live', 'notify']);  // Sat Dec 12 8:00 pm ET
  assert.deepEqual(due('2026-12-05T18:00:00Z'), []);                  // Sat Dec 5: not listed
  assert.deepEqual(due('2026-12-25T18:00:00Z'), ['live']);            // Fri Dec 25 1:00 pm ET
  // DST weeks: the same ET wall-clock slot on both sides of the change.
  assert.deepEqual(due('2026-10-29T23:00:00Z'), ['live']);            // Thu Oct 29 7:00 pm EDT
  assert.deepEqual(due('2026-11-01T17:30:00Z'), ['live']);            // Sun Nov 1 12:30 pm EST
  assert.deepEqual(due('2026-11-01T16:30:00Z'), ['players']);         // Sun Nov 1 11:30 am EST
  assert.deepEqual(due('2027-03-07T12:45:00Z'), ['players']);         // Sun Mar 7 7:45 am EST
  assert.deepEqual(due('2027-03-14T11:45:00Z'), ['players']);         // Sun Mar 14 7:45 am EDT
  assert.deepEqual(due('2027-03-14T12:45:00Z'), []);                  // ... 8:45 am EDT
});

test('dispatch payloads', async () => {
  const S = await load('schedule.js');
  assert.deepEqual(S.dispatchRequest('weekly'), { url: API + 'update-leagues.yml/dispatches',
    body: { ref: 'main', inputs: { script_to_run: 'all', as_scheduled: 'true' } } });
  assert.deepEqual(S.dispatchRequest('live'), { url: API + 'live-refresh.yml/dispatches', body: { ref: 'main', inputs: {} } });
  assert.deepEqual(S.dispatchRequest('players'), { url: API + 'scoreboard-players.yml/dispatches', body: { ref: 'main', inputs: {} } });
  assert.deepEqual(S.dispatchRequest('notify'), { url: API + 'game-notify.yml/dispatches',
    body: { ref: 'main', inputs: { mode: 'normal' } } });
  assert.deepEqual(S.dispatchRequest('sleeper'), { url: API + 'sleeper-postseason-matchups.yml/dispatches',
    body: { ref: 'main', inputs: { as_scheduled: 'true' } } });
});

// ---- Worker tick: dry run, real dispatch, token alert; no secret ever logged ----
const TOKEN = 'github_pat_SECRET_TOKEN_0123456789';
const HOOK = 'https://discord.com/api/webhooks/1/SECRET_HOOK_abcdef';
function harness(status) {
  const calls = [], lines = [];
  const fetchImpl = async (url, init = {}) => {
    calls.push({ url, init });
    const s = url === HOOK ? 204 : (init.method === 'POST' ? status : (status === 204 ? 200 : status));
    return { status: s, text: async () => (s >= 400 ? '{"message":"Bad credentials"}' : '') };
  };
  const log = { log: (...a) => lines.push(a.join(' ')), error: (...a) => lines.push(a.join(' ')) };
  return { calls, lines, fetchImpl, log };
}
const noSecret = (lines) => { for (const l of lines) { assert.ok(!l.includes(TOKEN), l); assert.ok(!l.includes('SECRET_HOOK'), l); } };

test('dry run logs and calls nothing (default when DRY_RUN unset)', async () => {
  const W = await load('index.js');
  for (const env of [{ DRY_RUN: '1' }, {}]) {
    const h = harness(204);
    const r = await W.runTick(at('2026-12-08T04:45:00Z'), { ...env, GH_TOKEN: TOKEN, DISCORD_WEBHOOK_LM_PRIVATE_DATA: HOOK }, h.fetchImpl, h.log);
    assert.deepEqual(r, [{ job: 'live', status: 'dry-run' }, { job: 'notify', status: 'dry-run' }]);
    assert.equal(h.calls.length, 0);
    assert.ok(h.lines.some((l) => l.includes('DRY_RUN would dispatch notify -> game-notify.yml {"mode":"normal"}')));
    noSecret(h.lines);
  }
});

test('live dispatch sends the exact request; token only in the header, never in logs', async () => {
  const W = await load('index.js');
  const h = harness(204);
  const r = await W.runTick(at('2026-12-09T17:00:00Z'), { DRY_RUN: '0', GH_TOKEN: TOKEN }, h.fetchImpl, h.log);
  assert.deepEqual(r, [{ job: 'sleeper', status: 204 }]);
  assert.equal(h.calls.length, 1);
  const c = h.calls[0];
  assert.equal(c.url, API + 'sleeper-postseason-matchups.yml/dispatches');
  assert.equal(c.init.method, 'POST');
  assert.equal(c.init.headers.Authorization, 'Bearer ' + TOKEN);
  assert.ok(c.init.headers['User-Agent']);
  assert.deepEqual(JSON.parse(c.init.body), { ref: 'main', inputs: { as_scheduled: 'true' } });
  assert.ok(h.lines.some((l) => l.includes('dispatched sleeper') && l.includes('status=204')));
  noSecret(h.lines);
});

test('rejected token: dispatch logged loudly, ONE LM-private alert per day, nothing secret logged', async () => {
  const W = await load('index.js');
  const h = harness(401);
  const env = { DRY_RUN: '0', GH_TOKEN: TOKEN, DISCORD_WEBHOOK_LM_PRIVATE_DATA: HOOK };
  const start = at('2026-12-07T05:00:00Z');  // Mon 12:00 am ET: a whole day of ticks
  for (let t = start; t < start + 24 * 3600e3; t += 5 * 60e3) await W.runTick(t, env, h.fetchImpl, h.log);
  const alerts = h.calls.filter((c) => c.url === HOOK);
  assert.equal(alerts.length, 1);
  assert.match(JSON.parse(alerts[0].init.body).content, /SCHEDULER_GH_TOKEN/);
  assert.ok(h.lines.some((l) => l.includes('TOKEN REJECTED')));
  noSecret(h.lines);
});

test('missing token in dry run: daily check still alerts, without a GitHub call', async () => {
  const W = await load('index.js');
  const h = harness(204);
  await W.runTick(at('2026-12-08T14:00:00Z'), { DISCORD_WEBHOOK_LM_PRIVATE_DATA: HOOK }, h.fetchImpl, h.log);  // 9:00 am ET
  assert.deepEqual(h.calls.map((c) => c.url), [HOOK]);
  noSecret(h.lines);
});
