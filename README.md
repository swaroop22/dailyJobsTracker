# Daily Jobs Tracker

A dashboard of new Java, Data Engineer, Python and AI/ML postings from LinkedIn, Indeed, Dice and Monster.
It scrapes once a day, puts each job in one category, merges duplicates across boards, and keeps daily counts.

```
DailyJobsTracker/
├── .env.example              every setting, with its default
├── docker-compose.yml
├── render.yaml               Render blueprint: API and database
├── backend/
│   ├── main.py               API endpoints and the daily scheduler
│   ├── scraper.py            one adapter per board
│   ├── classifier.py         category rules and the dedupe key
│   ├── pipeline.py           a run: fetch, classify, dedupe, store, count
│   ├── analytics.py          queries behind the dashboard
│   ├── database.py           tables (SQLite or PostgreSQL)
│   ├── demo_data.py          made-up postings for DEMO_MODE
│   ├── config.py             reads the environment
│   ├── requirements.txt, requirements-dev.txt, Dockerfile
│   └── tests/
└── frontend/                 Next.js, Tailwind CSS, Recharts
    ├── app/
    │   ├── page.tsx, layout.tsx, globals.css
    │   └── api/[...path]/route.ts   forwards /api/* to the backend
    ├── components/
    │   ├── Dashboard.tsx, KpiCards.tsx, BoardStatusBar.tsx
    │   ├── CategoryBreakdownChart.tsx, TrendChart.tsx, ChartCard.tsx
    │   └── JobTable.tsx
    ├── lib/api.ts            types and data fetching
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

## Deploy: Render (API) and Vercel (dashboard)

1. **Render:** choose New > Blueprint and pick this repository. `render.yaml` sets up the API and a PostgreSQL
   database. Both are paid plans, and Render shows the price before you confirm. A free web service sleeps when idle
   and would miss the daily scrape.
2. Copy the API's address from Render, and check that `<address>/api/health` answers.
3. **Vercel:** import this repository, set the root directory to `frontend`, and add the environment variable
   `BACKEND_URL` with the API's address.

Boards block cloud servers sooner than home connections, so expect to need `PROXIES` (add it in Render's environment
settings).

There is no login: anyone with the address can view the dashboard and press Refresh (at most once per
`REFRESH_COOLDOWN_SECONDS`). Put it behind Vercel's deployment protection or similar if that matters.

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
