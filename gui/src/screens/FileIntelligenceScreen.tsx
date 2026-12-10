import { useRef, useState } from 'react';
import { useUltron } from '../store/ultronStore';

export function FileIntelligenceScreen() {
  const {
    state,
    setActiveDocument,
    addDocument,
    addMemory,
    connectedRepo,
    githubSessionToken,
  } = useUltron();
  const [search, setSearch] = useState('');
  const [entitiesShown, setEntitiesShown] = useState(false);
  const [savedMemoryToast, setSavedMemoryToast] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [selectedRepoPath, setSelectedRepoPath] = useState('');
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const selectedDoc =
    state.documents.find((d) => d.id === state.activeDocumentId) || state.documents[0];

  const filteredDocs = state.documents.filter((d) =>
    d.name.toLowerCase().includes(search.toLowerCase())
  );

  const analyzeContent = async (fileName: string, sizeLabel: string, text: string) => {
    let summary = `Locally indexed ${fileName} (${sizeLabel}). Ready for semantic search and entity extraction.`;
    let entities = [fileName, 'Local Sandbox', 'Indexed Document'];

    try {
      const res = await fetch('/api/ai/analyze-file', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ fileName, content: text.slice(0, 8000) }),
      });
      if (res.ok) {
        const data = (await res.json()) as { summary?: string; entities?: string[] };
        if (data.summary) summary = data.summary;
        if (Array.isArray(data.entities) && data.entities.length > 0) entities = data.entities;
      }
    } catch {
      // keep fallback
    }

    addDocument({
      id: `doc-${Date.now()}`,
      name: fileName,
      size: sizeLabel,
      status: 'Ready',
      progress: 100,
      summary,
      entities,
      rawText: text.slice(0, 4000),
    });
    setEntitiesShown(true);
  };

  const handleFiles = async (files: FileList | null) => {
    const file = files?.[0];
    if (!file) return;
    setAnalyzing(true);
    const sizeLabel =
      file.size > 1024 * 1024
        ? `${(file.size / (1024 * 1024)).toFixed(1)} MB`
        : `${Math.max(1, Math.round(file.size / 1024))} KB`;

    const text = await file.text().catch(() => '');
    await analyzeContent(file.name, sizeLabel, text);
    setAnalyzing(false);
  };

  const handleAnalyzeGitHubFile = async () => {
    if (!connectedRepo || analyzing) return;
    const targetPath =
      selectedRepoPath || connectedRepo.activeFilePath || connectedRepo.files[0]?.path;
    if (!targetPath) return;

    setAnalyzing(true);
    try {
      const headers: Record<string, string> = {};
      if (githubSessionToken) headers.Authorization = `Bearer ${githubSessionToken}`;
      const params = new URLSearchParams({
        path: targetPath,
        ref: connectedRepo.repo.activeBranch,
      });
      const res = await fetch(
        `/api/github/file/${encodeURIComponent(connectedRepo.repo.owner)}/${encodeURIComponent(connectedRepo.repo.name)}?${params.toString()}`,
        { headers }
      );
      if (res.ok) {
        const data = (await res.json()) as { content?: string; size?: number };
        const byteSize = data.size ?? (data.content?.length || 0);
        const sizeLabel =
          byteSize > 1024 * 1024
            ? `${(byteSize / (1024 * 1024)).toFixed(1)} MB`
            : `${Math.max(1, Math.round(byteSize / 1024))} KB`;
        await analyzeContent(
          `${connectedRepo.repo.name}/${targetPath}`,
          sizeLabel,
          data.content || ''
        );
      }
    } finally {
      setAnalyzing(false);
    }
  };

  return (
    <div className="relative z-10 flex-1 flex flex-col min-w-0">
      <header className="sticky top-0 z-20 bg-dark-surface-container-low/90 border-b border-dark-outline-variant/40 pl-12 pr-gutter-xl lg:pl-gutter-xl py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
        <h1 className="font-headline text-headline-md text-dark-on-surface">File Intelligence</h1>
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search indexed documents..."
          className="w-64 px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border border-dark-outline-variant/50 text-body-sm text-dark-on-surface placeholder:text-dark-on-surface-variant focus:outline-none"
        />
      </header>

      <main className="flex-1 p-gutter-xl grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
        <section className="lg:col-span-7 flex flex-col gap-gutter-lg">
          <input
            ref={fileInputRef}
            type="file"
            accept=".txt,.md,.ts,.tsx,.py,.json,.csv,.pdf,.docx"
            className="hidden"
            onChange={(e) => void handleFiles(e.target.files)}
          />
          <div
            onClick={() => fileInputRef.current?.click()}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              void handleFiles(e.dataTransfer.files);
            }}
            className="p-gutter-xl rounded-lg border border-dashed border-dark-primary-container/50 bg-dark-surface-container-lowest flex flex-col items-center text-center gap-gutter-sm cursor-pointer hover:bg-dark-surface-container-low transition-colors"
          >
            <span className="material-symbols-outlined text-[28px] text-dark-primary" aria-hidden="true">
              upload_file
            </span>
            <h2 className="font-headline text-headline-md text-dark-on-surface">
              {analyzing ? 'Indexing document...' : 'Drop documents for local indexing'}
            </h2>
            <p className="font-body text-body-sm text-dark-on-surface-variant">
              PDF, DOCX, Markdown, Python, and TypeScript files processed locally.
            </p>
          </div>

          {connectedRepo && connectedRepo.files.length > 0 && (
            <div className="p-gutter-md rounded-md bg-dark-surface-container-low border border-dark-primary-container/40 flex flex-wrap items-center justify-between gap-gutter-sm">
              <div className="flex flex-col gap-0.5 min-w-0">
                <span className="font-title text-title-md text-dark-primary">
                  Analyze File from {connectedRepo.repo.fullName}
                </span>
                <span className="font-mono text-mono-sm text-dark-on-surface-variant">
                  Branch: {connectedRepo.repo.activeBranch}
                </span>
              </div>
              <div className="flex items-center gap-gutter-sm flex-1 justify-end min-w-[240px]">
                <select
                  aria-label="Choose GitHub repository file"
                  value={
                    selectedRepoPath ||
                    connectedRepo.activeFilePath ||
                    connectedRepo.files[0]?.path ||
                    ''
                  }
                  onChange={(e) => setSelectedRepoPath(e.target.value)}
                  className="max-w-xs px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border border-dark-outline-variant/50 font-mono text-mono-sm text-dark-on-surface focus:outline-none cursor-pointer"
                >
                  {connectedRepo.files.slice(0, 80).map((f) => (
                    <option key={f.path} value={f.path} className="bg-dark-surface-container">
                      {f.path}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  disabled={analyzing}
                  onClick={() => void handleAnalyzeGitHubFile()}
                  className="px-gutter-md py-gutter-xs rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-sm cursor-pointer whitespace-nowrap disabled:opacity-60"
                >
                  {analyzing ? 'Indexing...' : 'Index Repo File'}
                </button>
              </div>
            </div>
          )}

          <div className="flex flex-col gap-gutter-sm">
            {filteredDocs.map((doc) => {
              const selected = doc.id === selectedDoc.id;
              return (
                <button
                  key={doc.id}
                  type="button"
                  onClick={() => {
                    setActiveDocument(doc.id);
                    setEntitiesShown(false);
                  }}
                  className={`text-left p-gutter-md rounded-md bg-dark-surface-container border flex items-center justify-between cursor-pointer ${
                    selected
                      ? 'star-selected border-dark-primary-container/40 bg-dark-surface-container-high/60'
                      : 'border-dark-outline-variant/40 hover:bg-dark-surface-container-high/40'
                  }`}
                >
                  <div className="flex flex-col">
                    <span className="font-title text-title-md text-dark-on-surface">{doc.name}</span>
                    <span className="font-mono text-mono-sm text-dark-on-surface-variant">
                      {doc.size} · {doc.status === 'Ready' ? 'Indexed' : 'Extracting'}
                    </span>
                  </div>
                  <span
                    className={`font-mono text-mono-sm tabular-nums ${
                      doc.status === 'Ready' ? 'text-success' : 'text-dark-primary'
                    }`}
                  >
                    {doc.status === 'Ready' ? 'Ready' : `${doc.progress}%`}
                  </span>
                </button>
              );
            })}
          </div>
        </section>

        <aside className="lg:col-span-5 rounded-md bg-dark-surface-container-low border border-dark-outline-variant/40 p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-headline text-headline-md text-dark-primary">
            AI Summary · {selectedDoc.name}
          </h2>
          <p className="font-body text-body-md text-dark-on-surface text-pretty">
            {selectedDoc.summary}
          </p>

          {entitiesShown && (
            <div className="p-gutter-sm rounded bg-dark-surface-container flex flex-col gap-gutter-xs">
              <span className="font-mono text-mono-sm text-dark-secondary">Extracted Key Entities</span>
              <span className="font-mono text-mono-sm text-dark-on-surface">
                {selectedDoc.entities.join(' · ')}
              </span>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-gutter-sm">
            <button
              type="button"
              onClick={() => setEntitiesShown(true)}
              className="px-gutter-md py-gutter-xs rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-lg cursor-pointer"
            >
              Extract Key Entities
            </button>
            <button
              type="button"
              onClick={() => {
                addMemory('PROJECT', selectedDoc.name, selectedDoc.summary);
                setSavedMemoryToast(true);
                window.setTimeout(() => setSavedMemoryToast(false), 1800);
              }}
              className="px-gutter-md py-gutter-xs rounded bg-dark-surface-container-high border border-dark-outline-variant/50 text-dark-on-surface font-label text-label-lg cursor-pointer"
            >
              {savedMemoryToast ? 'Saved to Memory' : 'Save to Memory'}
            </button>
          </div>
        </aside>
      </main>
    </div>
  );
}
