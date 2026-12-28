'use client';

import { useState } from 'react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { type Breakdown, type BreakdownRow, PLATFORMS, PLATFORM_COLOR, type Platform, shortDay } from '@/lib/api';
import { useApi } from '@/lib/useApi';
import ChartCard, { ChartTooltip } from './ChartCard';

interface SegmentProps { x?: number; y?: number; width?: number; height?: number; payload?: BreakdownRow; platform: Platform }

const listings = (row: BreakdownRow) => PLATFORMS.reduce((sum, platform) => sum + row[platform], 0);

/** One stack segment: 2px gap below its neighbor. Only the top one is rounded and labeled. */
function Segment({ x = 0, y = 0, width = 0, height = 0, payload, platform }: SegmentProps) {
  if (!payload || height <= 0) return null;
  const isTop = PLATFORMS.findLast((name) => payload[name] > 0) === platform;
  const top = isTop ? y : y + 2;
  const h = Math.max(isTop ? height : height - 2, 1);
  const r = isTop ? Math.min(4, h, width / 2) : 0;
  return (
    <g>
      <path
        d={`M${x},${top + h}V${top + r}Q${x},${top} ${x + r},${top}H${x + width - r}Q${x + width},${top} ${x + width},${top + r}V${top + h}Z`}
        fill={PLATFORM_COLOR[platform]}
      />
      {isTop && (
        <text x={x + width / 2} y={top - 7} textAnchor="middle" fontSize={13} fontWeight={600} fill="var(--ink)">
          {listings(payload)}
        </text>
      )}
    </g>
  );
}

export default function CategoryBreakdownChart({ version }: { version: number }) {
  const [day, setDay] = useState(''); // '' means the latest tracked day
  const { data, error, loading } = useApi<Breakdown>(`/api/breakdown${day ? `?day=${day}` : ''}`, version);
  const rows = data?.rows ?? [];
  return (
    <ChartCard
      title="Listings by category and board"
      subtitle="A job on two boards counts under both"
      error={error}
      loading={loading}
      empty={!data?.day}
      legend={PLATFORMS.map((name) => ({ name, color: PLATFORM_COLOR[name] }))}
      columns={['Category', ...PLATFORMS, 'Unique jobs']}
      rows={rows.map((row) => [row.category, ...PLATFORMS.map((name) => row[name]), row.unique])}
      control={
        <select className="field w-auto" aria-label="Day" value={day} onChange={(event) => setDay(event.target.value)}>
          <option value="">Latest{data?.days[0] ? ` (${shortDay(data.days[0])})` : ''}</option>
          {data?.days.slice(1).map((value) => <option key={value} value={value}>{shortDay(value)}</option>)}
        </select>
      }
    >
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} margin={{ top: 24, right: 0, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--line)" />
          <XAxis dataKey="category" interval={0} tickLine={false} axisLine={{ stroke: 'var(--axis)' }} tick={{ fill: 'var(--muted)', fontSize: 12 }} />
          <YAxis allowDecimals={false} width={36} tickLine={false} axisLine={false} tick={{ fill: 'var(--muted)', fontSize: 12 }} />
          <Tooltip
            cursor={{ fill: 'var(--line)', opacity: 0.5 }}
            isAnimationActive={false}
            content={({ active, payload }) => {
              const row = payload?.[0]?.payload as BreakdownRow | undefined;
              if (!active || !row) return null;
              return (
                <ChartTooltip
                  title={row.category}
                  rows={PLATFORMS.toReversed().map((name) => ({ name, value: row[name], color: PLATFORM_COLOR[name] }))}
                  note={`${listings(row)} listings for ${row.unique} unique jobs`}
                />
              );
            }}
          />
          {PLATFORMS.map((name) => (
            <Bar
              key={name}
              dataKey={name}
              stackId="boards"
              maxBarSize={24}
              isAnimationActive={false}
              shape={(props: unknown) => <Segment {...(props as object)} platform={name} />}
            />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}
