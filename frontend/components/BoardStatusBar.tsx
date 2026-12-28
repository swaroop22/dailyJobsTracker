import type { BoardStatus, Run } from '@/lib/api';

const LOOK: Record<BoardStatus, { icon: string; label: string; color: string }> = {
  running: { icon: '…', label: 'Checking', color: 'var(--axis)' },
  success: { icon: '✓', label: 'Success', color: 'var(--good)' },
  partial: { icon: '!', label: 'Partial', color: 'var(--warning)' },
  blocked: { icon: '×', label: 'Blocked', color: 'var(--critical)' },
  rate_limited: { icon: '!', label: 'Rate limited', color: 'var(--warning)' },
  error: { icon: '×', label: 'Error', color: 'var(--critical)' },
};

export default function BoardStatusBar({ run }: { run: Run | null }) {
  if (!run) return null;
  return (
    <section aria-label="Status of each job board in the latest run" aria-live="polite" className="overflow-hidden rounded-lg border border-line bg-line">
      <ul className="grid gap-px sm:grid-cols-2 lg:grid-cols-4">
        {run.platforms.map((board) => {
          const look = LOOK[board.status];
          const detail = [
            board.found ? `${board.found} found, ${board.new ?? 0} new` : null,
            board.unmatched ? `${board.unmatched} outside the four categories` : null,
            board.message || null,
          ].filter(Boolean).join('. ');
          return (
            <li key={board.platform} className="flex gap-3 bg-surface p-4">
              <span
                aria-hidden
                className={`mt-0.5 grid size-5 shrink-0 place-items-center rounded-full text-xs font-bold text-[#0b0b0b] ${board.status === 'running' ? 'animate-pulse' : ''}`}
                style={{ background: look.color }}
              >
                {look.icon}
              </span>
              <div className="min-w-0 text-sm">
                <p><span className="font-semibold">{board.platform}</span> <span className="text-muted">{look.label}</span></p>
                {detail && <p className="text-muted break-words">{detail}</p>}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
