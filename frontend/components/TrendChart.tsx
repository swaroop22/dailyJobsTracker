'use client';

import { useState } from 'react';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { CATEGORIES, CATEGORY_COLOR, type TrendPoint, shortDay } from '@/lib/api';
import { useApi } from '@/lib/useApi';
import ChartCard, { ChartTooltip } from './ChartCard';

const RANGES = [7, 30] as const;

/** Change from the day before, or null if either day has no count. */
function dayChange(points: TrendPoint[], index: number): string | null {
  const now = points[index]?.total;
  const before = points[index - 1]?.total;
  if (now == null || before == null) return null;
  const diff = now - before;
  const pct = before ? ` (${diff >= 0 ? '+' : '−'}${Math.abs(Math.round((100 * diff) / before))}%)` : '';
  return `${diff >= 0 ? '+' : '−'}${Math.abs(diff)}${pct}`;
}

export default function TrendChart({ version }: { version: number }) {
  const [days, setDays] = useState<(typeof RANGES)[number]>(30);
  const { data, error, loading } = useApi<TrendPoint[]>(`/api/trend?days=${days}`, version);
  const points = data ?? [];
  const latest = points.findLastIndex((point) => point.total !== null);
  const change = dayChange(points, latest);
  return (
    <ChartCard
      title="New unique jobs per day"
      subtitle={latest < 0 ? 'By category' : `${points[latest].total} on ${shortDay(points[latest].day)}${change ? `, ${change} from the day before` : ''}`}
      error={error}
      loading={loading}
      empty={latest < 0}
      legend={CATEGORIES.map((name) => ({ name, color: CATEGORY_COLOR[name], line: true }))}
      columns={['Day', ...CATEGORIES, 'Total', 'Change']}
      rows={points.map((point, i) => [
        shortDay(point.day), ...CATEGORIES.map((name) => point[name] ?? '–'), point.total ?? '–', dayChange(points, i) ?? '–',
      ]).reverse()}
      control={
        <div role="group" aria-label="Range" className="flex">
          {RANGES.map((range) => (
            <button
              key={range}
              type="button"
              aria-pressed={days === range}
              onClick={() => setDays(range)}
              className={`button first:rounded-r-none last:-ml-px last:rounded-l-none ${days === range ? 'relative border-accent text-accent' : ''}`}
            >
              {range} days
            </button>
          ))}
        </div>
      }
    >
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={points} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--line)" />
          <XAxis dataKey="day" tickFormatter={shortDay} minTickGap={28} tickLine={false} axisLine={{ stroke: 'var(--axis)' }} tick={{ fill: 'var(--muted)', fontSize: 12 }} />
          <YAxis allowDecimals={false} width={36} tickLine={false} axisLine={false} tick={{ fill: 'var(--muted)', fontSize: 12 }} />
          <Tooltip
            cursor={{ stroke: 'var(--axis)' }}
            isAnimationActive={false}
            content={({ active, payload }) => {
              const point = payload?.[0]?.payload as TrendPoint | undefined;
              if (!active || !point) return null;
              const diff = dayChange(points, points.indexOf(point));
              return (
                <ChartTooltip
                  title={shortDay(point.day)}
                  rows={[
                    ...CATEGORIES.map((name) => ({ name, value: point[name], color: CATEGORY_COLOR[name] })),
                    { name: 'Total', value: point.total },
                  ]}
                  note={diff ? `${diff} from the day before` : undefined}
                />
              );
            }}
          />
          {CATEGORIES.map((name) => (
            <Line
              key={name}
              dataKey={name}
              stroke={CATEGORY_COLOR[name]}
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
              // With only a day or two of history there is no line to see, so show dots.
              dot={points.filter((p) => p.total !== null).length < 8 ? { r: 4, fill: CATEGORY_COLOR[name], stroke: 'var(--surface)', strokeWidth: 2 } : false}
              activeDot={{ r: 5, stroke: 'var(--surface)', strokeWidth: 2 }}
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}
