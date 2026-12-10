import { useRef, useState } from 'react';
import { useUltron } from '../store/ultronStore';

export function KnowledgeMemoryScreen() {
  const { state, addMemory, clearSessionContext } = useUltron();
  const [newMemoryText, setNewMemoryText] = useState('');
  const [category, setCategory] = useState<'PREFERENCE' | 'PROJECT'>('PREFERENCE');
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const handleExportVault = () => {
    const blob = new Blob([JSON.stringify(state.memories, null, 2)], {
      type: 'application/json',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'ultron-memory-vault.json';
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleImportFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const text = typeof reader.result === 'string' ? reader.result : '';
      try {
        const parsed = JSON.parse(text) as Array<{
          category?: 'PREFERENCE' | 'PROJECT' | 'ENTITY';
          source?: string;
          content?: string;
        }>;
        if (Array.isArray(parsed)) {
          parsed.forEach((item) => {
            if (item.content) {
              addMemory(item.category || 'PROJECT', item.source || file.name, item.content);
            }
          });
          return;
        }
      } catch {
        // Fallback: import raw text line
      }
      if (text.trim()) {
        addMemory('PROJECT', file.name, text.trim().slice(0, 280));
      }
    };
    reader.readAsText(file);
  };

  const handleAddMemory = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newMemoryText.trim()) return;
    addMemory(category, 'User', newMemoryText.trim());
    setNewMemoryText('');
  };

  return (
    <div className="relative z-10 flex-1 flex flex-col min-w-0">
      <header className="sticky top-0 z-20 bg-dark-surface-container-low/90 border-b border-dark-outline-variant/40 pl-12 pr-gutter-xl lg:pl-gutter-xl py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
        <h1 className="font-headline text-headline-md text-dark-on-surface">
          Knowledge &amp; Memory
        </h1>
        <div className="flex items-center gap-gutter-sm">
          <input
            ref={fileInputRef}
            type="file"
            accept=".json,.txt,.md"
            className="hidden"
            onChange={handleImportFile}
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="px-gutter-md py-gutter-xs rounded bg-dark-surface-container-high border border-dark-outline-variant/50 text-dark-on-surface font-label text-label-lg cursor-pointer"
          >
            Import
          </button>
          <button
            type="button"
            onClick={handleExportVault}
            className="px-gutter-md py-gutter-xs rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-lg cursor-pointer"
          >
            Export Vault
          </button>
        </div>
      </header>

      <main className="flex-1 p-gutter-xl grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
        <section className="lg:col-span-6 rounded-md bg-dark-surface-container-low border border-dark-primary-container/30 p-gutter-lg flex flex-col gap-gutter-md">
          <div className="flex items-center justify-between">
            <h2 className="font-headline text-headline-md text-dark-primary">Persistent Memory</h2>
            <span className="font-mono text-mono-sm text-dark-on-surface-variant">
              Encrypted SQLite
            </span>
          </div>

          <form onSubmit={handleAddMemory} className="flex flex-wrap gap-gutter-xs">
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value as 'PREFERENCE' | 'PROJECT')}
              className="rounded px-gutter-sm py-gutter-xs bg-dark-surface-container font-mono text-mono-sm text-dark-primary focus:outline-none"
            >
              <option value="PREFERENCE">PREFERENCE</option>
              <option value="PROJECT">PROJECT</option>
            </select>
            <input
              type="text"
              value={newMemoryText}
              onChange={(e) => setNewMemoryText(e.target.value)}
              placeholder="Store a new persistent rule or project fact..."
              className="flex-1 min-w-[180px] rounded px-gutter-sm py-gutter-xs bg-dark-surface-container text-body-sm text-dark-on-surface placeholder:text-dark-on-surface-variant focus:outline-none"
            />
            <button
              type="submit"
              className="px-gutter-md py-gutter-xs rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-sm cursor-pointer"
            >
              Save
            </button>
          </form>

          <div className="flex flex-col gap-gutter-sm">
            {state.memories.map((mem) => (
              <article
                key={mem.id}
                className="p-gutter-md rounded bg-dark-surface-container border border-dark-outline-variant/40 flex flex-col gap-gutter-xs"
              >
                <div className="flex items-center justify-between">
                  <span
                    className={`font-mono text-mono-sm ${
                      mem.category === 'PREFERENCE' ? 'text-dark-primary' : 'text-dark-secondary'
                    }`}
                  >
                    {mem.category} · {mem.id}
                  </span>
                  <span className="font-mono text-mono-sm text-dark-on-surface-variant">
                    Source: {mem.source}
                  </span>
                </div>
                <p className="font-body text-body-md text-dark-on-surface">{mem.content}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="lg:col-span-6 rounded-md bg-dark-surface-container-low border border-dark-tertiary/40 p-gutter-lg flex flex-col gap-gutter-md">
          <div className="flex items-center justify-between">
            <h2 className="font-headline text-headline-md text-dark-tertiary">
              Temporary Session Context
            </h2>
            <button
              type="button"
              onClick={clearSessionContext}
              className="font-label text-label-sm text-dark-error hover:underline cursor-pointer"
            >
              Clear Session
            </button>
          </div>
          <div className="flex flex-col gap-gutter-sm">
            {state.sessionContext.length === 0 ? (
              <div className="p-gutter-md rounded bg-dark-surface-container font-mono text-mono-sm text-dark-on-surface-variant">
                Session context cleared. No ephemeral items active.
              </div>
            ) : (
              state.sessionContext.map((item) => (
                <article
                  key={item.id}
                  className="p-gutter-md rounded bg-dark-surface-container border border-dark-outline-variant/40 flex flex-col gap-gutter-xs"
                >
                  <span className="font-mono text-mono-sm text-dark-tertiary">{item.label}</span>
                  <p className="font-body text-body-md text-dark-on-surface">{item.content}</p>
                </article>
              ))
            )}
          </div>
        </section>
      </main>
    </div>
  );
}
