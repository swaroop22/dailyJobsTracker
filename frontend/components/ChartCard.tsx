'use client';

import { type ReactNode, useState } from 'react';

interface Props {
  title: string;
  subtitle: ReactNode;
  control: ReactNode;
  legend: { name: string; color: string; line?: boolean }[];
  columns: string[];
  rows: (string | number)[][];
  error: string | null;
  loading: boolean;
  empty: boolean;
  children: ReactNode;
}

/** Frame shared by both charts: title, control, legend, and a table of the same numbers. */
export default function ChartCard({ title, subtitle, control, legend, columns, rows, error, loading, empty, children }: Props) {
  const [asTable, setAsTable] = useState(false);
  return (
    <section className="card flex flex-col gap-4" aria-label={title}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="font-semibold">{title}</h2>
          <p className="text-sm text-muted">{subtitle}</p>
        </div>
        <div className="flex gap-2">
          {control}
          <button type="button" className="button" aria-pressed={asTable} onClick={() => setAsTable(!asTable)}>
            {asTable ? 'Chart' : 'Table'}
          </button>
        </div>
      </div>
      {error ? <p role="alert" className="grid h-72 place-items-center text-sm">{error}</p>
        : empty ? <p className="grid h-72 place-items-center text-sm text-muted">{loading ? 'Loading…' : 'No counts yet. They appear after the first run.'}</p>
        : asTable ? (
          <div className="h-80 overflow-auto" tabIndex={0} role="region" aria-label={`${title}, table`}>
            <table className="w-full text-sm tabular-nums">
              <thead className="sticky top-0 bg-surface">
                <tr>{columns.map((name, i) => <th key={name} scope="col" className={`border-b border-axis p-2 font-medium ${i ? 'text-right' : 'text-left'}`}>{name}</th>)}</tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row[0]} className="border-b border-line">
                    {row.map((cell, i) => <td key={columns[i]} className={`p-2 whitespace-nowrap ${i ? 'text-right' : 'text-left'}`}>{cell}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className={`flex flex-col gap-3 transition-opacity ${loading ? 'opacity-60' : ''}`}>
            <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted">
              {legend.map((item) => (
                <li key={item.name} className="flex items-center gap-1.5">
                  <span aria-hidden className={item.line ? 'h-0.5 w-4 rounded' : 'size-2.5 rounded-xs'} style={{ background: item.color }} />
                  {item.name}
                </li>
              ))}
            </ul>
            <div className="h-72">{children}</div>
          </div>
        )}
    </section>
  );
}

export function ChartTooltip({ title, rows, note }: {
  title: string;
  rows: { name: string; value: number | null; color?: string }[];
  note?: string;
}) {
  return (
    <div className="rounded-md border border-axis bg-surface px-3 py-2 text-sm shadow-md">
      <p className="mb-1 text-muted">{title}</p>
      {rows.map((row) => (
        <p key={row.name} className="flex items-center gap-2">
          <span aria-hidden className="h-0.5 w-3 rounded" style={{ background: row.color ?? 'transparent' }} />
          <strong className="min-w-8 text-right font-semibold tabular-nums">{row.value ?? '–'}</strong>
          <span className="text-muted">{row.name}</span>
        </p>
      ))}
      {note && <p className="mt-1 max-w-52 text-xs text-muted">{note}</p>}
    </div>
  );
}
