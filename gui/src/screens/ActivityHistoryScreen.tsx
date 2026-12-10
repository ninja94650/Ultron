import { useState } from 'react';
import { useUltron } from '../store/ultronStore';

export function ActivityHistoryScreen() {
  const { state } = useUltron();
  const [filter, setFilter] = useState('');

  const filtered = state.auditEvents.filter(
    (ev) =>
      ev.title.toLowerCase().includes(filter.toLowerCase()) ||
      ev.meta.toLowerCase().includes(filter.toLowerCase())
  );

  const timeColor = (tone: string) => {
    if (tone === 'success') return 'text-success';
    if (tone === 'warning') return 'text-warning';
    if (tone === 'error') return 'text-dark-error';
    return 'text-dark-primary';
  };

  return (
    <div className="relative z-10 flex-1 flex flex-col min-w-0">
      <header className="sticky top-0 z-20 bg-dark-surface-container-low/90 border-b border-dark-outline-variant/40 pl-12 pr-gutter-xl lg:pl-gutter-xl py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
        <h1 className="font-headline text-headline-md text-dark-on-surface">
          Activity History &amp; Audit Timeline
        </h1>
        <input
          type="search"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          placeholder="Filter events..."
          className="w-64 px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border border-dark-outline-variant/50 text-body-sm text-dark-on-surface placeholder:text-dark-on-surface-variant focus:outline-none"
        />
      </header>

      <main className="flex-1 p-gutter-xl flex flex-col gap-gutter-md max-w-5xl">
        {filtered.length === 0 ? (
          <div className="p-gutter-lg rounded-md bg-dark-surface-container font-mono text-mono-sm text-dark-on-surface-variant">
            No audit events match "{filter}".
          </div>
        ) : (
          filtered.map((ev) => (
            <article
              key={ev.id}
              className="p-gutter-md rounded-md bg-dark-surface-container border border-dark-outline-variant/40 flex items-center justify-between gap-gutter-md"
            >
              <div className="flex flex-col gap-gutter-xs min-w-0">
                <span className="font-title text-title-md text-dark-on-surface truncate">
                  {ev.title}
                </span>
                <span
                  className={`font-mono text-mono-sm ${
                    ev.tone === 'warning' ? 'text-warning' : 'text-dark-on-surface-variant'
                  }`}
                >
                  {ev.meta}
                </span>
              </div>
              <span className={`font-mono text-mono-sm tabular-nums shrink-0 ${timeColor(ev.tone)}`}>
                {ev.time}
              </span>
            </article>
          ))
        )}
      </main>
    </div>
  );
}
