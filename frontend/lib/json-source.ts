// Answers the dashboard's requests from the JSON files in the GitHub repository, for the
// setup with no backend server. The results match backend/analytics.py.
import { type BoardStatus, type BreakdownRow, CATEGORIES, type Category, type Job, PLATFORMS, type Platform, type Run } from './api';

const REPO = process.env.GITHUB_REPO ?? 'swaroop22/dailyJobsTracker';
const BRANCH = process.env.GITHUB_BRANCH ?? 'main';
const TOKEN = process.env.GH_ACTIONS_TOKEN; // optional: lets Refresh start the workflow
const DATA_URL = process.env.DATA_URL; // optional: read the files from somewhere else
const WORKFLOW = 'scrape.yml';
const JOB_DAYS = 30; // the table covers this many days; counts go back to the start
const COOLDOWN_MS = 5 * 60_000;

interface StoredJob extends Job { salary_annual: number | null; first_seen_at: string }
type Counts = Record<string, Record<string, Record<string, number>>>; // day -> platform -> category
interface Meta { timezone: string; last_updated: string | null; run: Run | null }

export class HttpError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

function github(path: string, init: RequestInit = {}): Promise<Response> {
  return fetch(`https://api.github.com/repos/${REPO}/${path}`, {
    ...init,
    cache: 'no-store',
    signal: AbortSignal.timeout(20_000),
    headers: { Accept: 'application/vnd.github+json', Authorization: `Bearer ${TOKEN}`, ...init.headers },
  });
}

async function readFile<T>(name: string, fallback: T): Promise<T> {
  // GitHub's public file server can lag five minutes behind a commit. The API does not.
  const response = TOKEN && !DATA_URL
    ? await github(`contents/data/${name}?ref=${BRANCH}`, { headers: { Accept: 'application/vnd.github.raw+json' } })
    : await fetch(`${DATA_URL ?? `https://raw.githubusercontent.com/${REPO}/${BRANCH}/data`}/${name}`, {
      cache: 'no-store', signal: AbortSignal.timeout(20_000),
    });
  if (response.status === 404) return fallback;
  if (!response.ok) throw new HttpError(502, `Could not read the job data from GitHub (HTTP ${response.status}).`);
  return response.json();
}

// Kept in memory between requests, and dropped when a new run is published.
let cached: { key: string; expires: number; data: Promise<{ counts: Counts; jobs: StoredJob[] }> } | null = null;

async function load() {
  const meta = await readFile<Meta>('meta.json', { timezone: 'America/New_York', last_updated: null, run: null });
  const key = `${meta.run?.id}:${meta.run?.finished_at}`;
  if (!cached || cached.key !== key || cached.expires < Date.now()) {
    const data = (async () => {
      const counts = await readFile<Counts>('daily_counts.json', {});
      const days = Object.keys(counts).sort().slice(-JOB_DAYS);
      const files = await Promise.all(days.map((day) => readFile<StoredJob[]>(`jobs/${day}.json`, [])));
      return { counts, jobs: files.flat() };
    })();
    const entry = { key, expires: Date.now() + 5 * 60_000, data };
    cached = entry;
    data.catch(() => { if (cached === entry) cached = null; });
  }
  return { meta, ...(await cached.data) };
}

const round = (value: number, digits = 0) => Math.round(value * 10 ** digits) / 10 ** digits;

function topGrowing(counts: Counts) {
  const [previousDay, latestDay] = Object.keys(counts).sort().slice(-2);
  if (!latestDay) return null;
  const at = (day: string, category: Category) => counts[day].all?.[category] ?? 0;
  const growth = (category: Category) => {
    const before = at(previousDay, category);
    const now = at(latestDay, category);
    return before ? (now - before) / before : now;
  };
  const best = CATEGORIES.reduce((a, b) => (growth(b) > growth(a) ? b : a));
  const before = at(previousDay, best);
  const now = at(latestDay, best);
  return {
    category: now > before ? best : null,
    current: now, previous: before,
    change_pct: before ? round((100 * (now - before)) / before, 1) : null,
    current_day: latestDay, previous_day: previousDay,
  };
}

async function summary() {
  const { meta, counts, jobs } = await load();
  const since = Date.now() - 24 * 3600_000;
  const recent = jobs.filter((job) => Date.parse(job.first_seen_at) >= since);
  const remote = recent.filter((job) => job.is_remote).length;
  return {
    demo_mode: false,
    timezone: meta.timezone,
    total_24h: recent.length,
    remote_24h: remote,
    remote_pct: recent.length ? round((100 * remote) / recent.length) : null,
    top_growing: topGrowing(counts),
    last_updated: meta.last_updated,
    // Without a token the page links to GitHub, where the owner can start a run.
    refresh_url: TOKEN ? null : `https://github.com/${REPO}/actions/workflows/${WORKFLOW}`,
  };
}

async function breakdown(query: URLSearchParams) {
  const { counts } = await load();
  const days = Object.keys(counts).sort().reverse().slice(0, 30);
  const day = query.get('day') ?? days[0] ?? null;
  const values = (day && Object.hasOwn(counts, day) && counts[day]) || {};
  const rows = CATEGORIES.map((category) => ({
    category,
    unique: values.all?.[category] ?? 0,
    ...Object.fromEntries(PLATFORMS.map((name) => [name, values[name]?.[category] ?? 0])),
  }) as BreakdownRow);
  return { day, days, rows };
}

async function trend(query: URLSearchParams) {
  const { meta, counts } = await load();
  const length = Math.min(90, Math.max(2, Number(query.get('days')) || 30));
  // en-CA formats a date as YYYY-MM-DD.
  const today = Date.parse(new Intl.DateTimeFormat('en-CA', { timeZone: meta.timezone }).format(new Date()));
  return Array.from({ length }, (_, i) => {
    const day = new Date(today - (length - 1 - i) * 86_400_000).toISOString().slice(0, 10);
    const values = counts[day]?.all;
    return {
      day,
      ...Object.fromEntries(CATEGORIES.map((name) => [name, values ? values[name] ?? 0 : null])),
      total: values ? CATEGORIES.reduce((sum, name) => sum + (values[name] ?? 0), 0) : null,
    };
  });
}

/** Descending, with missing values last. */
function descending<T extends string | number>(a: T | null, b: T | null): number {
  if (a === b) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  return a < b ? 1 : -1;
}

async function listJobs(query: URLSearchParams) {
  const { jobs } = await load();
  const text = (name: string) => (query.get(name) ?? '').trim().toLowerCase().slice(0, 100);
  const words = text('q').split(/\s+/).filter(Boolean);
  const location = text('location');
  const category = query.get('category');
  const platform = query.get('platform');
  const remote = query.get('remote');
  const matches = jobs.filter((job) =>
    words.every((word) => job.title.toLowerCase().includes(word) || job.company?.toLowerCase().includes(word))
    && (!category || job.category === category)
    && (!platform || job.sources.some((source) => source.platform === platform))
    && (!remote || job.is_remote === (remote === 'true'))
    && (!location || job.location?.toLowerCase().includes(location)));

  const sort = query.get('sort');
  const company = (job: StoredJob) => job.company?.toLowerCase() ?? null;
  matches.sort((a, b) => {
    let order: number;
    if (sort === 'salary') order = descending(a.salary_annual, b.salary_annual);
    else if (sort === 'company') {
      const [x, y] = [company(a), company(b)];
      order = x === null || y === null ? descending(x, y) : descending(y, x);
    } else order = descending(a.date_posted, b.date_posted) || descending(a.first_seen_at, b.first_seen_at);
    return order || b.id - a.id;
  });

  const size = Math.min(100, Math.max(1, Number(query.get('page_size')) || 25));
  const page = Math.max(1, Math.floor(Number(query.get('page')) || 1));
  return {
    total: matches.length, page, page_size: size,
    items: matches.slice((page - 1) * size, page * size).map((job): Job => ({
      id: job.id, title: job.title, company: job.company, location: job.location,
      category: job.category, is_remote: job.is_remote,
      salary_min: job.salary_min, salary_max: job.salary_max,
      salary_interval: job.salary_interval, salary_currency: job.salary_currency,
      date_posted: job.date_posted,
      sources: job.sources.map(({ platform: name, url }) => ({ platform: name, url })),
    })),
  };
}

interface WorkflowRun { id: number; status: string; created_at: string }

async function newestWorkflowRun(): Promise<WorkflowRun | null> {
  const response = await github(`actions/workflows/${WORKFLOW}/runs?per_page=1`);
  if (!response.ok) throw new HttpError(502, `GitHub did not return the run status (HTTP ${response.status}).`);
  return (await response.json()).workflow_runs[0] ?? null;
}

async function latestRun(): Promise<Run | null> {
  const workflow = TOKEN ? await newestWorkflowRun() : null;
  const { run } = await readFile<Meta>('meta.json', { timezone: '', last_updated: null, run: null });
  if (!workflow || workflow.status === 'completed') return run;
  return {
    id: (run?.id ?? 0) + 1, trigger: 'manual', status: 'running', new_jobs: 0,
    started_at: workflow.created_at, finished_at: null,
    platforms: PLATFORMS.map((platform: Platform) => ({ platform, status: 'running' as BoardStatus })),
  };
}

async function startRun(): Promise<Run | null> {
  if (!TOKEN) throw new HttpError(403, 'Refresh is not set up here. Start a run from the Actions tab on GitHub.');
  const before = await newestWorkflowRun();
  if (before && before.status === 'completed') {
    const wait = COOLDOWN_MS - (Date.now() - Date.parse(before.created_at));
    if (wait > 0) throw new HttpError(429, `The boards were just checked. Try again in ${Math.ceil(wait / 1000)} seconds.`);
  }
  if (!before || before.status === 'completed') {
    const response = await github(`actions/workflows/${WORKFLOW}/dispatches`, {
      method: 'POST', body: JSON.stringify({ ref: BRANCH }),
    });
    if (!response.ok) throw new HttpError(502, `GitHub did not start the run (HTTP ${response.status}). Check GH_ACTIONS_TOKEN.`);
    // A new run can take 10 to 20 seconds to be listed.
    for (let i = 0; i < 25 && (await newestWorkflowRun())?.id === before?.id; i++) {
      await new Promise((resolve) => setTimeout(resolve, 1000));
    }
  }
  return latestRun();
}

export async function answer(method: string, path: string, query: URLSearchParams): Promise<Response> {
  const routes: Record<string, () => Promise<unknown>> = {
    'GET health': async () => ({ status: 'ok', demo_mode: false }),
    'GET summary': summary,
    'GET breakdown': () => breakdown(query),
    'GET trend': () => trend(query),
    'GET jobs': () => listJobs(query),
    'GET refresh': latestRun,
    'POST refresh': startRun,
  };
  const name = `${method} ${path}`;
  if (!Object.hasOwn(routes, name)) return Response.json({ detail: 'Not found' }, { status: 404 });
  try {
    return Response.json(await routes[name](), { status: method === 'POST' ? 202 : 200 });
  } catch (error) {
    if (error instanceof HttpError) return Response.json({ detail: error.message }, { status: error.status });
    console.error(error);
    return Response.json({ detail: 'Could not read the job data from GitHub.' }, { status: 502 });
  }
}
