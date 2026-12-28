import { useCallback, useEffect, useState } from 'react';

export const CATEGORIES = ['AI/ML', 'Data Engineer', 'Java', 'Python'] as const;
export const PLATFORMS = ['LinkedIn', 'Indeed', 'Dice', 'Monster'] as const;
export type Category = (typeof CATEGORIES)[number];
export type Platform = (typeof PLATFORMS)[number];

export const PLATFORM_COLOR: Record<Platform, string> = {
  LinkedIn: 'var(--linkedin)', Indeed: 'var(--indeed)', Dice: 'var(--dice)', Monster: 'var(--monster)',
};
export const CATEGORY_COLOR: Record<Category, string> = {
  'AI/ML': 'var(--aiml)', 'Data Engineer': 'var(--data)', Java: 'var(--java)', Python: 'var(--python)',
};

export interface Summary {
  demo_mode: boolean;
  timezone: string;
  total_24h: number;
  remote_24h: number;
  remote_pct: number | null;
  last_updated: string | null;
  top_growing: {
    category: Category | null;
    current: number;
    previous: number;
    change_pct: number | null;
    current_day: string;
    previous_day: string;
  } | null;
}

export type BreakdownRow = { category: Category; unique: number } & Record<Platform, number>;
export interface Breakdown { day: string | null; days: string[]; rows: BreakdownRow[] }
export type TrendPoint = { day: string; total: number | null } & Record<Category, number | null>;

export interface Job {
  id: number;
  title: string;
  company: string | null;
  location: string | null;
  category: Category;
  is_remote: boolean;
  salary_min: number | null;
  salary_max: number | null;
  salary_interval: string | null;
  salary_currency: string | null;
  date_posted: string | null;
  sources: { platform: Platform; url: string }[];
}
export interface JobPage { total: number; page: number; page_size: number; items: Job[] }

export type BoardStatus = 'running' | 'success' | 'partial' | 'blocked' | 'rate_limited' | 'error';
export interface Run {
  id: number;
  trigger: string;
  status: 'running' | 'success' | 'partial' | 'failed';
  new_jobs: number;
  started_at: string;
  finished_at: string | null;
  platforms: { platform: Platform; status: BoardStatus; message?: string; found?: number; new?: number; unmatched?: number }[];
}

export async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof body?.detail === 'string' ? body.detail : `Request failed (${response.status})`);
  }
  return body as T;
}

/** Fetch `url`, again whenever it or `version` changes. Old data stays up while new data loads. */
export function useApi<T>(url: string, version = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    request<T>(url, { signal: controller.signal })
      .then((result) => { setData(result); setError(null); setLoading(false); })
      .catch((reason: Error) => {
        if (controller.signal.aborted) return;
        setError(reason.message);
        setLoading(false);
      });
    return () => controller.abort();
  }, [url, version, attempt]);
  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  return { data, error, loading, reload };
}

/** "2026-12-27" -> "Dec 27", without shifting the day across time zones. */
export function shortDay(day: string): string {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
}

export function salaryText(job: Job): string | null {
  const { salary_min: low, salary_max: high, salary_interval: interval } = job;
  if (low === null && high === null) return null;
  const format = new Intl.NumberFormat('en-US', {
    style: 'currency', currency: job.salary_currency ?? 'USD', maximumFractionDigits: 0,
    ...((high ?? low ?? 0) >= 10_000 ? { notation: 'compact' as const } : {}),
  });
  const range = [...new Set([low, high].filter((n) => n !== null).map((n) => format.format(n)))].join(' – ');
  const unit: Record<string, string> = { yearly: 'yr', monthly: 'mo', weekly: 'wk', daily: 'day', hourly: 'hr' };
  return interval && unit[interval] ? `${range} / ${unit[interval]}` : range;
}
