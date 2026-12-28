'use client';

import { useEffect, useRef, useState } from 'react';
import { type Run, type Summary, request } from '@/lib/api';
import { useApi } from '@/lib/useApi';
import BoardStatusBar from './BoardStatusBar';
import CategoryBreakdownChart from './CategoryBreakdownChart';
import JobTable from './JobTable';
import KpiCards from './KpiCards';
import TrendChart from './TrendChart';

export default function Dashboard() {
  const [version, setVersion] = useState(0); // goes up when a run finishes, so every panel refetches
  const [run, setRun] = useState<Run | null>(null);
  const [starting, setStarting] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const summary = useApi<Summary>('/api/summary', version);
  const lastSeen = useRef<string | undefined>(undefined);
  const running = run?.status === 'running';

  useEffect(() => {
    let cancelled = false;
    const poll = () => request<Run | null>('/api/refresh')
      .then((latest) => { if (!cancelled) setRun(latest); })
      .catch(() => {}); // the panels report an unreachable API themselves
    poll();
    // Every 1.5 s during a run; otherwise once a minute, to notice scheduled runs.
    const timer = setInterval(poll, running ? 1500 : 60_000);
    return () => { cancelled = true; clearInterval(timer); };
  }, [running]);

  useEffect(() => {
    if (!run) return;
    const seen = `${run.id}:${run.status}`;
    if (lastSeen.current && lastSeen.current !== seen && run.status !== 'running') setVersion((n) => n + 1);
    lastSeen.current = seen;
  }, [run]);

  async function refresh() {
    setStarting(true);
    setNotice(null);
    try {
      setRun(await request<Run>('/api/refresh', { method: 'POST' }));
    } catch (error) {
      setNotice((error as Error).message);
    } finally {
      setStarting(false);
    }
  }

  return (
    <main className="mx-auto flex max-w-7xl flex-col gap-4 px-4 py-6 sm:gap-5 sm:px-6 sm:py-8">
      <header className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Daily Jobs Tracker</h1>
          <p className="text-sm text-muted">New Java, Data Engineer, Python and AI/ML postings, updated daily</p>
        </div>
        {summary.data?.refresh_url ? (
          <a href={summary.data.refresh_url} target="_blank" rel="noopener noreferrer" className="button">
            Run on GitHub
          </a>
        ) : (
          <button
            type="button"
            onClick={refresh}
            disabled={starting || running}
            className="button border-transparent bg-accent text-on-accent hover:bg-accent hover:opacity-90"
          >
            {running ? 'Checking boards…' : starting ? 'Starting…' : 'Refresh now'}
          </button>
        )}
      </header>

      {summary.data?.demo_mode && (
        <p className="rounded-lg border border-line bg-surface px-4 py-3 text-sm">
          <strong className="font-semibold">Demo data.</strong> These postings and companies are made up, and links open a
          search on the board. Set <code>DEMO_MODE=false</code> to track real jobs.
        </p>
      )}
      {notice && <p role="alert" className="rounded-lg border border-axis bg-surface px-4 py-3 text-sm">{notice}</p>}

      <BoardStatusBar run={run} />
      <KpiCards summary={summary.data} error={summary.error} />
      <div className="grid gap-4 sm:gap-5 lg:grid-cols-2">
        <CategoryBreakdownChart version={version} />
        <TrendChart version={version} />
      </div>
      <JobTable version={version} />
    </main>
  );
}
