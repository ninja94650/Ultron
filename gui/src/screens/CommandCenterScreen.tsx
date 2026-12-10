import { useState } from 'react';
import { UltronBotCore3D } from '../components/UltronBotCore3D';
import { useUltron } from '../store/ultronStore';

export function CommandCenterScreen() {
  const {
    setScreen,
    botState,
    setBotState,
    state,
    setActiveThread,
    addAuditEvent,
    connectedRepo,
    getRepoContextSummary,
  } = useUltron();
  const [command, setCommand] = useState('');
  const [feedback, setFeedback] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const connectedCount = state.connectors.filter((c) => c.status === 'Connected').length;
  const memoryCount = 1282 + state.memories.length;

  const handleVoicePrompt = () => {
    setBotState('listening');
    setFeedback('Acoustic array listening... Speak or enter a command.');
    const SpeechRec =
      (window as unknown as Record<string, unknown>).SpeechRecognition ||
      (window as unknown as Record<string, unknown>).webkitSpeechRecognition;

    if (typeof SpeechRec === 'function') {
      try {
        const rec = new (SpeechRec as new () => {
          lang: string;
          onresult: (e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
          onerror: () => void;
          onend: () => void;
          start: () => void;
        })();
        rec.lang = 'en-US';
        rec.onresult = (e) => {
          const text = e.results?.[0]?.[0]?.transcript || '';
          if (text) {
            setCommand(text);
            setFeedback(`Captured voice command: "${text}"`);
          }
          setBotState('idle');
        };
        rec.onerror = () => setBotState('idle');
        rec.onend = () => setBotState('idle');
        rec.start();
        return;
      } catch {
        // Fallback below
      }
    }
    window.setTimeout(() => {
      setBotState('idle');
      setCommand(
        connectedRepo
          ? `Summarize the architecture and latest commits in ${connectedRepo.repo.fullName}`
          : 'Summarize security status and open workflows'
      );
      setFeedback('Voice capture simulated (mic unavailable in headless mode).');
    }, 900);
  };

  const handleExecute = async (e: React.FormEvent) => {
    e.preventDefault();
    const val = command.trim();
    if (!val || loading) return;

    setLoading(true);
    setBotState('thinking');
    setFeedback(`Processing command: "${val}"...`);

    try {
      const res = await fetch('/api/ai/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: val,
          memories: state.memories,
          workflowStatus: state.workflowStatus,
          connectorsCount: connectedCount,
          repoContext: getRepoContextSummary(),
        }),
      });
      const data = (await res.json()) as { reply?: string; error?: string };
      if (!res.ok) {
        setFeedback(data.error || 'Command inference failed.');
      } else {
        setBotState('speaking');
        setFeedback(data.reply || 'Command executed.');
        addAuditEvent(`Command Center · "${val.slice(0, 38)}"`, 'Executed via ULTRON Core', 'success');
      }
    } catch {
      setFeedback('Unable to reach ULTRON inference server.');
    } finally {
      setLoading(false);
      setCommand('');
      window.setTimeout(() => setBotState('idle'), 1400);
    }
  };

  return (
    <div className="flex-1 flex flex-col min-w-0">
      {/* Top Status Bar */}
      <header className="sticky top-0 z-20 bg-dark-surface-container-low/90 border-b border-dark-outline-variant/40 pl-12 pr-gutter-xl lg:pl-gutter-xl py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
        <div className="flex items-center gap-gutter-md">
          <h1 className="font-headline text-headline-md text-dark-on-surface">Command Center</h1>
          <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-dark-surface-container border border-success/40 text-success font-mono text-mono-sm">
            <span className="w-2 h-2 rounded-full bg-success" aria-hidden="true" />
            <span>ONLINE</span>
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-gutter-sm">
          <button
            type="button"
            onClick={() => setScreen(connectedRepo ? 'developer-studio' : 'tools-connectors')}
            className={`px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border font-mono text-mono-sm cursor-pointer transition-colors ${
              connectedRepo
                ? 'border-success/40 text-success hover:bg-dark-surface-container-high'
                : 'border-dark-primary-container/50 text-dark-primary hover:bg-dark-surface-container-high'
            }`}
          >
            {connectedRepo
              ? `GitHub · ${connectedRepo.repo.fullName} (${connectedRepo.repo.activeBranch})`
              : 'Connect Ultron GitHub Repo'}
          </button>
          <span className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border border-dark-outline-variant/40 font-mono text-mono-sm text-dark-primary">
            Llama-3.3-70B · Ollama
          </span>
          <span className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border border-dark-outline-variant/40 font-mono text-mono-sm text-dark-secondary">
            Mic Ready
          </span>
          <span className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border border-dark-tertiary/40 font-mono text-mono-sm text-dark-tertiary">
            Local-First
          </span>
          <button
            type="button"
            onClick={() => setScreen('settings')}
            aria-label="Settings"
            className="w-8 h-8 rounded bg-dark-surface-container border border-dark-outline-variant/40 flex items-center justify-center text-dark-on-surface-variant hover:text-dark-on-surface cursor-pointer"
          >
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
              tune
            </span>
          </button>
        </div>
      </header>

      {/* Workspace Grid */}
      <main className="flex-1 p-gutter-xl grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
        {/* Left & Center Hero (8 cols) */}
        <div className="lg:col-span-8 flex flex-col gap-gutter-lg">
          {/* Holographic Orb + Command Input */}
          <section className="rounded-lg bg-dark-surface-container-lowest border border-dark-primary-container/30 p-gutter-xl flex flex-col items-center gap-gutter-lg">
            <div className="flex flex-col items-center text-center gap-gutter-xs">
              <span className="font-mono text-mono-sm text-dark-primary uppercase tracking-wider">
                {connectedRepo
                  ? `Connected · ${connectedRepo.repo.fullName} (${connectedRepo.files.length} files)`
                  : 'System Ready · Local Inference Active'}
              </span>
              <h2 className="font-headline text-headline-lg text-dark-on-surface text-balance">
                Good morning. How can ULTRON assist you?
              </h2>
            </div>

            {/* Central Animated 3D Orange Holographic Bot Core */}
            <div className="relative w-64 h-60 flex items-center justify-center">
              <UltronBotCore3D botState={botState} variant="compact" />
            </div>

            {/* Voice & Text Command Input */}
            <form
              onSubmit={handleExecute}
              className="w-full max-w-2xl flex items-center gap-gutter-sm p-gutter-sm rounded-md bg-dark-surface-container border border-dark-outline-variant/60"
            >
              <button
                type="button"
                onClick={handleVoicePrompt}
                aria-label="Activate voice input"
                className={`w-10 h-10 rounded border border-dark-primary-container/40 flex items-center justify-center shrink-0 cursor-pointer transition-colors ${
                  botState === 'listening'
                    ? 'bg-neon-amber/20 text-neon-amber'
                    : 'bg-dark-surface-container-high text-dark-primary hover:bg-dark-primary-container hover:text-dark-on-primary-container'
                }`}
              >
                <span className="material-symbols-outlined text-[20px]" aria-hidden="true">
                  mic
                </span>
              </button>
              <input
                type="text"
                value={command}
                onChange={(e) => setCommand(e.target.value)}
                placeholder={
                  connectedRepo
                    ? `Ask ULTRON about ${connectedRepo.repo.fullName}, run workflows, or inspect files...`
                    : 'Ask ULTRON, run a workflow, or inspect a file...'
                }
                className="flex-1 bg-transparent border-none text-body-md text-dark-on-surface placeholder:text-dark-on-surface-variant focus:outline-none focus:ring-0"
              />
              <button
                type="submit"
                disabled={loading}
                className="px-gutter-lg py-gutter-sm rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-lg hover:bg-dark-primary hover:text-dark-on-primary cursor-pointer disabled:opacity-60 whitespace-nowrap"
              >
                {loading ? 'Running...' : 'Execute'}
              </button>
            </form>

            {feedback && (
              <div className="w-full max-w-2xl p-gutter-md rounded bg-dark-surface-container border border-dark-primary-container/40 font-mono text-mono-sm text-dark-secondary text-pretty">
                {feedback}
              </div>
            )}

            {/* Quick Action Shortcuts */}
            <div className="flex flex-wrap items-center justify-center gap-gutter-sm">
              <button
                type="button"
                onClick={() => setScreen(connectedRepo ? 'developer-studio' : 'tools-connectors')}
                className="px-gutter-md py-gutter-xs rounded-full bg-dark-surface-container border border-dark-primary-container/50 text-dark-primary hover:border-dark-primary font-label text-label-sm cursor-pointer"
              >
                {connectedRepo ? 'Open Ultron Studio' : 'Connect Ultron Repo'}
              </button>
              <button
                type="button"
                onClick={() => setScreen('ai-chat')}
                className="px-gutter-md py-gutter-xs rounded-full bg-dark-surface-container border border-dark-outline-variant/50 text-dark-on-surface hover:border-dark-primary-container font-label text-label-sm cursor-pointer"
              >
                New Chat
              </button>
              <button
                type="button"
                onClick={() => setScreen('screen-vision')}
                className="px-gutter-md py-gutter-xs rounded-full bg-dark-surface-container border border-dark-outline-variant/50 text-dark-on-surface hover:border-dark-primary-container font-label text-label-sm cursor-pointer"
              >
                Capture Screen
              </button>
              <button
                type="button"
                onClick={() => setScreen('file-intelligence')}
                className="px-gutter-md py-gutter-xs rounded-full bg-dark-surface-container border border-dark-outline-variant/50 text-dark-on-surface hover:border-dark-primary-container font-label text-label-sm cursor-pointer"
              >
                Analyze Document
              </button>
              <button
                type="button"
                onClick={() => setScreen('workflows')}
                className="px-gutter-md py-gutter-xs rounded-full bg-dark-surface-container border border-dark-outline-variant/50 text-dark-on-surface hover:border-dark-primary-container font-label text-label-sm cursor-pointer"
              >
                Run Daily Digest
              </button>
              {(state.appliedCapabilities || []).slice(0, 4).map((cap) => (
                <button
                  key={cap.id}
                  type="button"
                  onClick={() => setCommand(cap.samplePrompt)}
                  className="px-gutter-md py-gutter-xs rounded-full bg-dark-surface-container border border-dark-secondary/50 text-dark-secondary hover:border-dark-primary font-label text-label-sm cursor-pointer"
                  title={cap.description}
                >
                  {cap.name}
                </button>
              ))}
            </div>
          </section>

          {/* Recent Conversations & Active Tasks */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-lg">
            <section className="rounded-md bg-dark-surface-container-low border border-dark-outline-variant/40 p-gutter-lg flex flex-col gap-gutter-md">
              <div className="flex items-center justify-between">
                <h3 className="font-headline text-headline-md text-dark-on-surface">
                  Recent Conversations
                </h3>
                <button
                  type="button"
                  onClick={() => setScreen('ai-chat')}
                  className="font-label text-label-sm text-dark-primary hover:underline cursor-pointer"
                >
                  Open Chat
                </button>
              </div>
              <div className="flex flex-col gap-gutter-sm">
                {state.threads.slice(0, 2).map((th) => (
                  <button
                    key={th.id}
                    type="button"
                    onClick={() => {
                      setActiveThread(th.id);
                      setScreen('ai-chat');
                    }}
                    className="text-left p-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/30 hover:border-dark-primary-container/50 flex flex-col gap-gutter-xs cursor-pointer"
                  >
                    <span className="font-title text-title-md text-dark-on-surface">{th.title}</span>
                    <span className="font-mono text-mono-sm text-dark-on-surface-variant tabular-nums">
                      {th.subtitle}
                    </span>
                  </button>
                ))}
              </div>
            </section>

            <section className="rounded-md bg-dark-surface-container-low border border-dark-outline-variant/40 p-gutter-lg flex flex-col gap-gutter-md">
              <div className="flex items-center justify-between">
                <h3 className="font-headline text-headline-md text-dark-on-surface">
                  {connectedRepo ? 'Ultron Repo Commits' : 'Active Workflows'}
                </h3>
                <button
                  type="button"
                  onClick={() => setScreen(connectedRepo ? 'developer-studio' : 'workflows')}
                  className="font-label text-label-sm text-dark-secondary hover:underline cursor-pointer"
                >
                  {connectedRepo ? 'Studio' : 'View All'}
                </button>
              </div>
              {connectedRepo && connectedRepo.commits.length > 0 ? (
                <div className="flex flex-col gap-gutter-sm">
                  {connectedRepo.commits.slice(0, 2).map((c) => (
                    <div
                      key={c.sha}
                      className="p-gutter-sm rounded bg-dark-surface-container border border-dark-primary-container/40 flex items-center justify-between gap-gutter-sm"
                    >
                      <div className="flex flex-col min-w-0">
                        <span className="font-title text-title-md text-dark-on-surface truncate">
                          {c.message}
                        </span>
                        <span className="font-mono text-mono-sm text-dark-primary">
                          {c.author}
                        </span>
                      </div>
                      <span className="font-mono text-mono-sm text-dark-on-surface-variant tabular-nums shrink-0">
                        {c.sha}
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="flex flex-col gap-gutter-sm">
                  <div className="p-gutter-sm rounded bg-dark-surface-container border border-dark-primary-container/40 flex items-center justify-between">
                    <div className="flex flex-col">
                      <span className="font-title text-title-md text-dark-on-surface">
                        Inbox Triage &amp; Tagging
                      </span>
                      <span className="font-mono text-mono-sm text-dark-primary">
                        Running · Step 3/5
                      </span>
                    </div>
                    <span className="font-mono text-mono-sm text-dark-on-surface-variant tabular-nums">
                      62%
                    </span>
                  </div>
                  <div className="p-gutter-sm rounded bg-dark-surface-container border border-warning/40 flex items-center justify-between">
                    <div className="flex flex-col">
                      <span className="font-title text-title-md text-dark-on-surface">
                        Repo Dependency Audit
                      </span>
                      <span className="font-mono text-mono-sm text-warning">
                        {state.workflowStatus}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => setScreen('workflows')}
                      className="font-label text-label-sm text-dark-primary hover:underline cursor-pointer"
                    >
                      Review
                    </button>
                  </div>
                </div>
              )}
            </section>
          </div>
        </div>

        {/* Right Rail: System Health & Recent Activity (4 cols) */}
        <aside className="lg:col-span-4 flex flex-col gap-gutter-lg">
          <section className="rounded-md bg-dark-surface-container-low border border-dark-outline-variant/40 p-gutter-lg flex flex-col gap-gutter-md">
            <h3 className="font-headline text-headline-md text-dark-on-surface">System Health</h3>
            <div className="grid grid-cols-2 gap-gutter-sm">
              <div className="p-gutter-md rounded bg-dark-surface-container border border-dark-outline-variant/30 flex flex-col gap-gutter-xs">
                <span className="font-label text-label-sm text-dark-on-surface-variant">
                  Local GPU VRAM
                </span>
                <span className="font-mono text-mono-lg text-dark-primary tabular-nums">
                  11.4 GB
                </span>
              </div>
              <div className="p-gutter-md rounded bg-dark-surface-container border border-dark-outline-variant/30 flex flex-col gap-gutter-xs">
                <span className="font-label text-label-sm text-dark-on-surface-variant">
                  Latency
                </span>
                <span className="font-mono text-mono-lg text-dark-secondary tabular-nums">
                  24 ms
                </span>
              </div>
              <div className="p-gutter-md rounded bg-dark-surface-container border border-dark-outline-variant/30 flex flex-col gap-gutter-xs">
                <span className="font-label text-label-sm text-dark-on-surface-variant">
                  Connectors
                </span>
                <span className="font-mono text-mono-lg text-success tabular-nums">
                  {connectedCount} / {state.connectors.length}
                </span>
              </div>
              <div className="p-gutter-md rounded bg-dark-surface-container border border-dark-outline-variant/30 flex flex-col gap-gutter-xs">
                <span className="font-label text-label-sm text-dark-on-surface-variant">
                  Memory Nodes
                </span>
                <span className="font-mono text-mono-lg text-dark-tertiary tabular-nums">
                  {memoryCount.toLocaleString()}
                </span>
              </div>
            </div>
          </section>

          <section className="rounded-md bg-dark-surface-container-low border border-dark-outline-variant/40 p-gutter-lg flex flex-col gap-gutter-md">
            <div className="flex items-center justify-between">
              <h3 className="font-headline text-headline-md text-dark-on-surface">
                Recent Activity
              </h3>
              <button
                type="button"
                onClick={() => setScreen('activity-history')}
                className="font-label text-label-sm text-dark-secondary hover:underline cursor-pointer"
              >
                Audit Log
              </button>
            </div>
            <div className="flex flex-col gap-gutter-sm">
              {state.auditEvents.slice(0, 4).map((ev) => (
                <div
                  key={ev.id}
                  className="p-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/30 flex items-center justify-between gap-gutter-sm"
                >
                  <span className="font-body text-body-sm text-dark-on-surface truncate">
                    {ev.title}
                  </span>
                  <span className="font-mono text-mono-sm text-dark-on-surface-variant tabular-nums shrink-0">
                    {ev.time}
                  </span>
                </div>
              ))}
            </div>
          </section>
        </aside>
      </main>
    </div>
  );
}
