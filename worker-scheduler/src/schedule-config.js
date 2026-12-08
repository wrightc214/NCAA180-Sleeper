// NCAA 180 scheduler -- WHAT runs WHEN. Edit this file only; the logic is in schedule.js / index.js.
//
// All times are America/New_York wall-clock (EDT/EST handled automatically), 24-hour "HH:MM".
// The Worker ticks every 5 minutes, so every time must be a multiple of 5 minutes.
// A rule is either
//   { job, days: ["Sun", ...], at: ["HH:MM", ...] }                  exact times, or
//   { job, days: [...], from: "HH:MM", to: "HH:MM", every: minutes }  a window (both ends included).
// Use `date: "YYYY-MM-DD"` instead of `days` for one-off dates (Saturday games, Christmas, holidays).
// A window must not cross midnight: split it into two rules.
// The GitHub crons stay as a backup. Both often fire at the same moment (EST); the second run queues
// behind the first, and the stateful workflows check out the branch tip (ref: github.ref) so it sees
// the first run's commits (ledgers, week_gate) and no-ops.
// After a change merges, .github/workflows/scheduler-worker.yml redeploys automatically.

export const TIME_ZONE = "America/New_York";

export const REPO = "wrightc214/NCAA180-Sleeper";
export const REF = "main";

// job -> workflow file + dispatch inputs (strings, as GitHub's dispatch API expects).
export const JOBS = {
  weekly:  { workflow: "update-leagues.yml",              inputs: { script_to_run: "all", as_scheduled: "true" } },
  live:    { workflow: "live-refresh.yml",                inputs: {} },
  players: { workflow: "scoreboard-players.yml",          inputs: {} },
  // mode defaults to "test" on a dispatch; "normal" is exactly what the scheduled run does.
  notify:  { workflow: "game-notify.yml",                 inputs: { mode: "normal" } },
  sleeper: { workflow: "sleeper-postseason-matchups.yml", inputs: { as_scheduled: "true" } },
};

export const RULES = [
  // Weekly update: Sleeper advances the week Tuesday at a variable time; week_gate makes extras no-ops.
  { job: "weekly", days: ["Tue"], from: "04:30", to: "22:30", every: 120 },
  { job: "weekly", days: ["Wed"], from: "00:30", to: "14:30", every: 120 },

  // Live scoreboard refresh.
  { job: "live", days: ["Thu"], from: "19:00", to: "23:45", every: 15 },
  { job: "live", days: ["Sun"], from: "12:00", to: "18:30", every: 30 },
  { job: "live", days: ["Sun"], from: "19:00", to: "23:45", every: 15 },
  { job: "live", days: ["Mon"], from: "19:00", to: "23:55", every: 5 },

  // Player statuses (one Sleeper call) before each game window.
  { job: "players", days: ["Sun"], at: ["07:45", "11:30", "14:30", "18:30"] },
  { job: "players", days: ["Mon", "Thu"], at: ["18:30"] },

  // Game notifications (incl. 5.49 decided posts) after each window; the job waits for live games itself.
  { job: "notify", days: ["Thu"], at: ["23:45"] },
  { job: "notify", days: ["Sun"], at: ["16:30", "19:45", "23:45"] },
  { job: "notify", days: ["Mon"], at: ["23:45"] },

  // Sleeper postseason matchup posts.
  { job: "sleeper", days: ["Wed"], at: ["12:00", "16:00"] },

  // ---- Dated game days (Saturday games, Christmas). Add/remove dates here each season. ----
  { job: "players", date: "2026-12-12", at: ["11:30", "15:30", "19:30"] },
  { job: "live",    date: "2026-12-12", from: "12:30", to: "23:45", every: 15 },
  { job: "notify",  date: "2026-12-12", at: ["16:30", "20:00", "23:45"] },

  { job: "players", date: "2026-12-19", at: ["11:30", "15:30", "19:30"] },
  { job: "live",    date: "2026-12-19", from: "12:30", to: "23:45", every: 15 },
  { job: "notify",  date: "2026-12-19", at: ["16:30", "20:00", "23:45"] },

  { job: "players", date: "2026-12-25", at: ["11:30", "15:30", "19:30"] },
  { job: "live",    date: "2026-12-25", from: "12:30", to: "23:45", every: 15 },
  { job: "notify",  date: "2026-12-25", at: ["16:30", "20:00", "23:45"] },
];

// Daily token check (read-only GitHub call). A rejected token posts ONE LM-private alert per day.
export const TOKEN_CHECK_AT = "09:00";
