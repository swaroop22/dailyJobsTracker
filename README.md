# Daily Jobs Tracker

A dashboard of new Java, Data Engineer, Python and AI/ML postings from LinkedIn, Indeed, Dice and Monster.
It scrapes once a day, puts each job in one category, merges duplicates across boards, and keeps daily counts.

```
DailyJobsTracker/
├── .env.example              every setting, with its default
├── docker-compose.yml
├── .github/workflows/scrape.yml   daily scrape on GitHub Actions
├── data/                     results as JSON, written by that workflow
├── backend/
│   ├── main.py               API endpoints and the daily scheduler
│   ├── scraper.py            one adapter per board
│   ├── classifier.py         category rules and the dedupe key
│   ├── pipeline.py           a run: fetch, classify, dedupe, store, count
│   ├── analytics.py          queries behind the dashboard
│   ├── database.py           tables (SQLite or PostgreSQL)
│   ├── json_store.py         loads and saves data/
│   ├── run_once.py           one scrape, for the workflow
│   ├── demo_data.py          made-up postings for DEMO_MODE
│   ├── config.py             reads the environment
│   ├── requirements.txt, requirements-dev.txt, Dockerfile
│   └── tests/
└── frontend/                 Next.js, Tailwind CSS, Recharts
    ├── app/
    │   ├── page.tsx, layout.tsx, globals.css
    │   └── api/[...path]/route.ts   answers /api/*, from the backend or data/
    ├── components/
    │   ├── Dashboard.tsx, KpiCards.tsx, BoardStatusBar.tsx
    │   ├── CategoryBreakdownChart.tsx, TrendChart.tsx, ChartCard.tsx
    │   └── JobTable.tsx
    ├── lib/api.ts, useApi.ts types and data fetching
    ├── lib/json-source.ts    answers /api/* from data/ on Vercel
    └── Dockerfile
```

## Run it locally

You need Python 3.11+ and Node 20.9+ (with nvm, `nvm install` in `frontend/` picks the version in `.nvmrc`).

Terminal 1, the API on port 8000:

```bash
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cd backend
uvicorn main:app --port 8000 --env-file ../.env
```

Terminal 2, the dashboard on http://localhost:3000:

```bash
cd frontend
nvm use
npm ci
npm run dev
```

It starts in demo mode with 30 days of made-up data. API docs are at http://localhost:8000/docs.

**To track real jobs,** set `DEMO_MODE=false` in `.env` and restart the API. It scrapes straight away if the last
run was over 24 hours ago, then daily at `SCRAPE_HOUR`. Demo and real data are kept in separate databases. History
builds up from the first real run, so the trend needs a few days.

Tests: `pip install -r backend/requirements-dev.txt && cd backend && pytest`

## Docker Compose

```bash
cp .env.example .env
docker compose up --build
```

Open http://localhost:3000. For PostgreSQL, set `DATABASE_URL` in `.env` as shown there and run
`docker compose --profile postgres up --build`.

## Deploy for free: GitHub Actions and Vercel

No server or database is needed. `.github/workflows/scrape.yml` scrapes every morning and commits the results to
`data/` as JSON. The dashboard on Vercel reads those files from this repository, which must stay public.

```
data/meta.json              latest run and its status on each board
data/daily_counts.json      new jobs per day, board and category
data/jobs/YYYY-MM-DD.json   unique jobs first seen that day
```

1. In [Vercel](https://vercel.com/new), import this repository and set the root directory to `frontend`. No environment
   variables are needed.
2. To scrape right away, open the repository's Actions tab, choose Daily scrape, then Run workflow.

By default the dashboard links to that page instead of showing "Refresh now". To get the button, create a fine-grained
GitHub token for this repository only, with Actions (read and write) and Contents (read), and add it in Vercel as
`GH_ACTIONS_TOKEN`. Anyone who can open the dashboard can then start a run, at most every 5 minutes.

New results can take about 5 minutes to show without a token. The job table covers the last 30 tracked days; the JSON
files keep everything. Settings from `.env.example` can be added under `env:` in the workflow, and `PROXIES` belongs in
a repository secret. In a fork, set `GITHUB_REPO=owner/name` in Vercel.

To run the full app on a server instead, deploy `backend/Dockerfile`, and set `BACKEND_URL` for the dashboard.

## How it works

**Categories.** AI/ML, then Data Engineer, then Java, then Python; the first match wins. The title decides if it
matches, and the description is read only if it does not. Postings that match nothing are dropped and counted in the
board's status. Descriptions often mention a keyword in passing; raise `DESCRIPTION_MIN_MENTIONS` to filter those out.

**Duplicates.** Jobs merge when company, title and location match after normalizing case, punctuation, "Inc."/"LLC",
"Sr."/"Senior" and state names. The table shows one row with a link per board.

**Counts.** A job belongs to the day the tracker first saw it. The breakdown chart counts listings, so a job on two
boards appears under both; every other figure counts unique jobs. Days with no successful run are gaps, not zeros.
Each search stops at `RESULTS_PER_TERM`, so counts track a steady sample, not the whole market.

**Boards**

| Board | Source | Notes |
|---|---|---|
| LinkedIn | `python-jobspy` | Rate limits quickly from one address, so terms are searched in turns of 10 jobs. Titles only, unless `LINKEDIN_FETCH_DESCRIPTION=true` |
| Indeed | `python-jobspy` | Includes descriptions |
| Dice | Dice's public MCP search endpoint | No key needed. Short summaries, not full descriptions |
| Monster | Public search page | Normally answers 403, shown as Blocked. Use `MONSTER_FEED_URL` for a licensed feed |

A board that fails never stops the others, and a run with some boards down is marked partial. `PROXIES` applies to all
four. Automated access may be against a board's terms of use, so check them before running this beyond personal use.

To add a board: subclass `Adapter` in `scraper.py` and add it to `PLATFORMS` and `live_adapters()`; add its name to the
filter list in `main.py`; add it to `PLATFORMS` and `PLATFORM_COLOR` in `frontend/lib/api.ts`.
