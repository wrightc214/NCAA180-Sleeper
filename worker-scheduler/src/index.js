// NCAA 180 scheduler Worker (task 5.30b.1).
// GitHub drops and delays scheduled runs; a Cloudflare cron fires reliably. Every 5 minutes this Worker
// works out which jobs are due (src/schedule-config.js, Eastern time) and starts those workflows through
// GitHub's workflow_dispatch API. The GitHub crons stay as a backup. When both fire together the second run
// queues; game-notify / update-leagues check out the branch tip so it sees the first run's ledger and week_gate.
//
// Deployed by .github/workflows/scheduler-worker.yml (not by hand).
// Secrets: GH_TOKEN (fine-grained, Actions read/write on this repo only),
//          DISCORD_WEBHOOK_LM_PRIVATE_DATA (dead-token alert).
// Var:     DRY_RUN -- anything other than "0" logs what it would dispatch and calls nothing.
// Free plan: one cron trigger, 50 subrequests and 10 ms CPU per run; a tick makes at most a handful of calls.
import { REPO } from "./schedule-config.js";
import { dueJobs, dispatchRequest, easternParts, tickOf, tokenCheckDue } from "./schedule.js";

const UA = "ncaa180-scheduler";

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(runTick(event.scheduledTime, env));
  },
};

function ghHeaders(env) {
  return {
    Authorization: `Bearer ${env.GH_TOKEN}`,
    Accept: "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": UA,
  };
}

// One tick. fetchImpl / log are injectable for the tests. Never logs env.GH_TOKEN or the webhook URL.
export async function runTick(ms, env, fetchImpl = fetch, log = console) {
  const at = tickOf(ms);
  const et = easternParts(at);
  const dry = String(env.DRY_RUN ?? "1") !== "0";
  const jobs = dueJobs(at);
  const results = [];

  if (!jobs.length) log.log(`tick ${et.label}: nothing due`);
  for (const job of jobs) {
    const { url, body } = dispatchRequest(job);
    const what = `${job} -> ${url.split("/workflows/")[1].replace("/dispatches", "")} ${JSON.stringify(body.inputs)}`;
    if (dry) {
      log.log(`tick ${et.label}: DRY_RUN would dispatch ${what}`);
      results.push({ job, status: "dry-run" });
      continue;
    }
    if (!env.GH_TOKEN) {
      log.error(`tick ${et.label}: GH_TOKEN secret is missing; NOT dispatched ${what}`);
      results.push({ job, status: "no-token" });
      continue;
    }
    try {
      const res = await fetchImpl(url, {
        method: "POST",
        headers: { ...ghHeaders(env), "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (res.status === 204) {
        log.log(`tick ${et.label}: dispatched ${what} status=204`);
      } else {
        const detail = (await res.text().catch(() => "")).slice(0, 200);
        const hint = res.status === 401 || res.status === 403 ? " TOKEN REJECTED (expired/revoked or missing Actions write)" : "";
        log.error(`tick ${et.label}: dispatch FAILED ${what} status=${res.status}${hint} ${detail}`);
      }
      results.push({ job, status: res.status });
    } catch (e) {
      log.error(`tick ${et.label}: dispatch ERROR ${what} ${e && e.message}`);
      results.push({ job, status: "error" });
    }
  }

  // Once a day (read-only, also in dry run): is the token still accepted? Alerts at most once per day.
  if (tokenCheckDue(at)) await checkToken(env, et, fetchImpl, log);
  return results;
}

async function checkToken(env, et, fetchImpl, log) {
  let problem = "";
  if (!env.GH_TOKEN) {
    problem = "the GH_TOKEN secret is missing (repo secret SCHEDULER_GH_TOKEN, then rerun the Scheduler Worker workflow)";
  } else {
    try {
      const res = await fetchImpl(`https://api.github.com/repos/${REPO}/actions/workflows?per_page=1`, { headers: ghHeaders(env) });
      // 404 = the fine-grained token cannot see this repo.
      if ([401, 403, 404].includes(res.status)) {
        problem = `GitHub rejected the scheduler token (HTTP ${res.status}). Make a new fine-grained token and replace repo secret SCHEDULER_GH_TOKEN, then rerun the Scheduler Worker workflow`;
      } else {
        log.log(`token check ${et.label}: status=${res.status}`);
      }
    } catch (e) {
      log.error(`token check ${et.label}: ERROR ${e && e.message}`);
    }
  }
  if (!problem) return;
  log.error(`token check ${et.label}: ${problem}`);
  if (!env.DISCORD_WEBHOOK_LM_PRIVATE_DATA) {
    log.error("token check: DISCORD_WEBHOOK_LM_PRIVATE_DATA secret is missing; alert NOT posted");
    return;
  }
  try {
    const res = await fetchImpl(env.DISCORD_WEBHOOK_LM_PRIVATE_DATA, {
      method: "POST",
      headers: { "Content-Type": "application/json", "User-Agent": UA },
      body: JSON.stringify({
        content: `:rotating_light: **Scheduler Worker (ncaa180-scheduler):** ${problem}. Until then only GitHub's own (unreliable) crons start the workflows.`,
        allowed_mentions: { parse: [] },
      }),
    });
    log.log(`token check: LM-private alert status=${res.status}`);
  } catch (e) {
    log.error("token check: alert ERROR (message withheld: it can contain the webhook URL)");
  }
}

