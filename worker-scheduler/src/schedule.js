// Pure schedule logic (no I/O): which jobs are due at a tick, and the dispatch request for each.
import { TIME_ZONE, REPO, REF, JOBS, RULES, TOKEN_CHECK_AT } from "./schedule-config.js";

export const TICK_MS = 5 * 60 * 1000;

const FMT = new Intl.DateTimeFormat("en-US", {
  timeZone: TIME_ZONE, weekday: "short", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

const toMin = (hhmm) => {
  const [h, m] = hhmm.split(":").map(Number);
  return h * 60 + m;
};

// Snap to the nearest 5-minute tick (Cloudflare's scheduledTime is already on it; this guards drift).
export function tickOf(ms) {
  return Math.round(ms / TICK_MS) * TICK_MS;
}

// { day: "Tue", date: "2026-12-08", minute: 570, label: "Tue 2026-12-08 09:30 ET" }
export function easternParts(ms) {
  const p = Object.fromEntries(FMT.formatToParts(new Date(ms)).map((x) => [x.type, x.value]));
  const date = `${p.year}-${p.month}-${p.day}`;
  const time = `${p.hour}:${p.minute}`;
  return { day: p.weekday, date, minute: toMin(time), label: `${p.weekday} ${date} ${time} ET` };
}

function ruleMatches(rule, et) {
  if (rule.date ? rule.date !== et.date : !(rule.days || []).includes(et.day)) return false;
  if (rule.at) return rule.at.some((t) => toMin(t) === et.minute);
  const from = toMin(rule.from), to = toMin(rule.to);
  return et.minute >= from && et.minute <= to && (et.minute - from) % rule.every === 0;
}

// Job names due at this instant, each once, in JOBS order.
export function dueJobs(ms, rules = RULES) {
  const et = easternParts(tickOf(ms));
  const due = new Set(rules.filter((r) => ruleMatches(r, et)).map((r) => r.job));
  return Object.keys(JOBS).filter((j) => due.has(j));
}

export function tokenCheckDue(ms) {
  return easternParts(tickOf(ms)).minute === toMin(TOKEN_CHECK_AT);
}

export function dispatchRequest(job) {
  const j = JOBS[job];
  return {
    url: `https://api.github.com/repos/${REPO}/actions/workflows/${j.workflow}/dispatches`,
    body: { ref: REF, inputs: { ...j.inputs } },
  };
}

// Config sanity, used by the tests: unknown jobs, bad times, windows crossing midnight.
export function validateRules(rules = RULES) {
  const errors = [];
  const ok = (t) => /^\d{2}:\d{2}$/.test(t) && toMin(t) < 1440 && toMin(t) % 5 === 0;
  rules.forEach((r, i) => {
    const where = `rule ${i} (${r.job})`;
    if (!JOBS[r.job]) errors.push(`${where}: unknown job`);
    if (!r.date === !r.days) errors.push(`${where}: give exactly one of days / date`);
    if (r.date && !/^\d{4}-\d{2}-\d{2}$/.test(r.date)) errors.push(`${where}: bad date`);
    if (r.at) {
      if (!r.at.every(ok)) errors.push(`${where}: bad time`);
    } else if (!ok(r.from || "") || !ok(r.to || "") || !(r.every > 0 && r.every % 5 === 0) || toMin(r.from) > toMin(r.to)) {
      errors.push(`${where}: bad window`);
    }
  });
  return errors;
}
