import type { ReactNode } from 'react';
import { type Summary, shortDay } from '@/lib/api';

function Tile({ label, value, children }: { label: string; value: ReactNode; children?: ReactNode }) {
  return (
    <div className="card">
      <h2 className="text-sm text-muted">{label}</h2>
      <p className="mt-1 text-xl font-semibold tracking-tight sm:text-3xl">{value}</p>
      <div className="mt-1 text-sm text-muted">{children}</div>
    </div>
  );
}

export default function KpiCards({ summary, error }: { summary: Summary | null; error: string | null }) {
  if (error && !summary) return <p role="alert" className="card text-sm">{error}</p>;

  const top = summary?.top_growing;
  const pct = summary?.remote_pct ?? null;
  const updated = summary?.last_updated ? new Date(summary.last_updated) : null;
  const zone = { timeZone: summary?.timezone };
  return (
    <section aria-label="Key figures" className="grid grid-cols-2 gap-4 sm:gap-5 lg:grid-cols-4">
      <Tile label="Unique jobs, last 24 hours" value={summary?.total_24h.toLocaleString('en-US') ?? '–'}>
        Each job counted once across boards
      </Tile>
      <Tile label="Top growing category" value={top ? top.category ?? 'None growing' : '–'}>
        {!summary ? null : !top ? 'Needs two days of history' : (
          <>
            {top.category && (
              <span className="font-medium text-up">
                ▲ {top.change_pct === null ? `${top.current} new` : `${top.change_pct}%`}{' '}
              </span>
            )}
            {shortDay(top.current_day)} vs {shortDay(top.previous_day)}
          </>
        )}
      </Tile>
      <Tile label="Remote vs onsite" value={pct === null ? '–' : `${pct}% / ${100 - pct}%`}>
        {pct !== null && (
          <div aria-hidden className="my-2 flex h-2 gap-0.5">
            {pct > 0 && <div className="rounded-full bg-accent" style={{ width: `${pct}%` }} />}
            {pct < 100 && <div className="flex-1 rounded-full bg-axis" />}
          </div>
        )}
        Onsite includes hybrid and unstated
      </Tile>
      <Tile
        label="Last updated"
        value={updated?.toLocaleTimeString('en-US', { ...zone, hour: 'numeric', minute: '2-digit' }) ?? 'Never'}
      >
        {updated?.toLocaleDateString('en-US', { ...zone, weekday: 'short', month: 'short', day: 'numeric' })}
        {updated && `, ${summary?.timezone.split('/').pop()?.replaceAll('_', ' ')} time`}
      </Tile>
    </section>
  );
}
