'use client';

import { useEffect, useState } from 'react';
import { CATEGORIES, type Job, type JobPage, PLATFORMS, salaryText, shortDay } from '@/lib/api';
import { useApi } from '@/lib/useApi';

const PAGE_SIZE = 25;
const EMPTY = { q: '', category: '', platform: '', remote: '', location: '', sort: 'newest' };

function Links({ job }: { job: Job }) {
  return (
    <span className="flex flex-wrap gap-x-3 gap-y-1">
      {job.sources.map((source) => (
        <a
          key={source.platform}
          href={source.url}
          target="_blank"
          rel="noopener noreferrer"
          aria-label={`View ${job.title} on ${source.platform}`}
          className="py-1 font-medium text-accent underline underline-offset-2"
        >
          {source.platform}
        </a>
      ))}
    </span>
  );
}

export default function JobTable({ version }: { version: number }) {
  const [filters, setFilters] = useState(EMPTY);
  const [applied, setApplied] = useState(EMPTY);
  const [page, setPage] = useState(1);

  // Wait for a pause in typing before searching.
  useEffect(() => {
    const timer = setTimeout(() => { setApplied(filters); setPage(1); }, 250);
    return () => clearTimeout(timer);
  }, [filters]);

  const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
  for (const [name, value] of Object.entries(applied)) if (value.trim()) params.set(name, value.trim());
  const { data, error, loading, reload } = useApi<JobPage>(`/api/jobs?${params}`, version);

  const set = (name: keyof typeof EMPTY) => (event: { target: { value: string } }) =>
    setFilters((current) => ({ ...current, [name]: event.target.value }));
  const filtered = Object.entries(filters).some(([name, value]) => name !== 'sort' && value !== '');
  const total = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <section aria-label="Jobs" className="card flex flex-col gap-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-semibold">Jobs</h2>
        <p aria-live="polite" className="text-sm text-muted">{data ? `${total.toLocaleString('en-US')} ${total === 1 ? 'job' : 'jobs'}` : ''}</p>
      </div>

      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-[2fr_1.3fr_1fr_1fr_1fr_1fr]">
        <input type="search" className="field" placeholder="Search title or company" aria-label="Search title or company" maxLength={100} value={filters.q} onChange={set('q')} />
        <input type="search" className="field" placeholder="Location" aria-label="Location" maxLength={100} value={filters.location} onChange={set('location')} />
        <select className="field" aria-label="Category" value={filters.category} onChange={set('category')}>
          <option value="">All categories</option>
          {CATEGORIES.map((name) => <option key={name}>{name}</option>)}
        </select>
        <select className="field" aria-label="Board" value={filters.platform} onChange={set('platform')}>
          <option value="">All boards</option>
          {PLATFORMS.map((name) => <option key={name}>{name}</option>)}
        </select>
        <select className="field" aria-label="Remote or onsite" value={filters.remote} onChange={set('remote')}>
          <option value="">Any workplace</option>
          <option value="true">Remote</option>
          <option value="false">Onsite</option>
        </select>
        <select className="field" aria-label="Sort by" value={filters.sort} onChange={set('sort')}>
          <option value="newest">Newest first</option>
          <option value="salary">Highest salary</option>
          <option value="company">Company A–Z</option>
        </select>
      </div>

      {error ? (
        <div role="alert" className="flex flex-wrap items-center gap-3 py-8 text-sm">{error}<button type="button" className="button" onClick={reload}>Try again</button></div>
      ) : !data ? <p className="py-8 text-sm text-muted">Loading…</p>
      : total === 0 ? (
        <div className="flex flex-wrap items-center gap-3 py-8 text-sm">
          {filtered ? 'No jobs match these filters.' : 'No jobs yet. They appear after the first run.'}
          {filtered && <button type="button" className="button" onClick={() => setFilters({ ...EMPTY, sort: filters.sort })}>Clear filters</button>}
        </div>
      ) : (
        <div className={`transition-opacity ${loading ? 'opacity-60' : ''}`}>
          <table className="hidden w-full text-left text-sm md:table">
            <thead className="text-muted">
              <tr className="border-b border-axis">
                {['Job', 'Category', 'Location', 'Salary', 'Posted', 'Apply / view'].map((name) => <th key={name} scope="col" className="py-2 pr-4 font-medium">{name}</th>)}
              </tr>
            </thead>
            <tbody>
              {data.items.map((job) => (
                <tr key={job.id} className="border-b border-line align-top">
                  <td className="py-3 pr-4"><p className="font-medium">{job.title}</p><p className="text-muted">{job.company ?? 'Company not listed'}</p></td>
                  <td className="py-3 pr-4 whitespace-nowrap">{job.category}</td>
                  <td className="py-3 pr-4"><p>{job.location ?? 'Not listed'}</p>{job.is_remote && job.location?.toLowerCase() !== 'remote' && <p className="text-muted">Remote</p>}</td>
                  <td className="py-3 pr-4 whitespace-nowrap tabular-nums">{salaryText(job) ?? <span className="text-muted">Not listed</span>}</td>
                  <td className="py-3 pr-4 whitespace-nowrap">{job.date_posted ? shortDay(job.date_posted) : <span className="text-muted">Unknown</span>}</td>
                  <td className="py-2"><Links job={job} /></td>
                </tr>
              ))}
            </tbody>
          </table>
          <ul className="md:hidden">
            {data.items.map((job) => (
              <li key={job.id} className="border-t border-line py-3 text-sm">
                <p className="font-medium">{job.title}</p>
                <p className="text-muted">{job.company ?? 'Company not listed'}</p>
                <p className="mt-1">{[job.category, job.location, job.is_remote && job.location?.toLowerCase() !== 'remote' ? 'Remote' : null].filter(Boolean).join(', ')}</p>
                <p className="text-muted">{[salaryText(job), job.date_posted && `Posted ${shortDay(job.date_posted)}`].filter(Boolean).join('. ')}</p>
                <Links job={job} />
              </li>
            ))}
          </ul>
        </div>
      )}

      {!error && pages > 1 && (
        <nav aria-label="Pages" className="flex items-center justify-between gap-3 text-sm">
          <button type="button" className="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
          <span className="text-muted">Page {page} of {pages.toLocaleString('en-US')}</span>
          <button type="button" className="button" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
        </nav>
      )}
    </section>
  );
}
