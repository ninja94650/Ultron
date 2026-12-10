import { useRef, useState } from 'react';
import { useUltron } from '../store/ultronStore';
import type { ChatAttachment } from '../types/ultron';

export function AiChatScreen() {
  const {
    state,
    setActiveThread,
    createThread,
    appendMessage,
    addAuditEvent,
    connectedRepo,
    getRepoContextSummary,
  } = useUltron();
  const [input, setInput] = useState('');
  const [attachment, setAttachment] = useState<ChatAttachment | null>(null);
  const [generating, setGenerating] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const activeThread =
    state.threads.find((t) => t.id === state.activeThreadId) || state.threads[0];

  const handleAttachFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const sizeKb = `${Math.max(1, Math.round(file.size / 1024))} KB`;
    const reader = new FileReader();
    reader.onload = () => {
      const content = typeof reader.result === 'string' ? reader.result.slice(0, 6000) : '';
      setAttachment({ name: `${file.name} · ${sizeKb}`, size: sizeKb, content });
    };
    reader.readAsText(file);
  };

  const handleVoiceInput = () => {
    const SpeechRec =
      (window as unknown as Record<string, unknown>).SpeechRecognition ||
      (window as unknown as Record<string, unknown>).webkitSpeechRecognition;

    if (typeof SpeechRec === 'function') {
      try {
        const rec = new (SpeechRec as new () => {
          lang: string;
          onresult: (e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
          start: () => void;
        })();
        rec.lang = 'en-US';
        rec.onresult = (e) => {
          const text = e.results?.[0]?.[0]?.transcript || '';
          if (text) setInput((prev) => (prev ? `${prev} ${text}` : text));
        };
        rec.start();
        return;
      } catch {
        // fallback below
      }
    }
    setInput('Verify zero-trust approval tokens across all IPC handlers.');
  };

  const sendPrompt = async (promptText: string, attached?: ChatAttachment | null) => {
    if (!promptText.trim() || generating) return;
    setErrorMsg(null);
    const threadId = activeThread.id;
    const now = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

    appendMessage(threadId, {
      id: `u-${Date.now()}`,
      role: 'user',
      content: promptText,
      timestamp: now,
      attachment: attached ?? undefined,
    });

    setGenerating(true);
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const res = await fetch('/api/ai/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: controller.signal,
        body: JSON.stringify({
          message: promptText,
          attachment: attached,
          history: activeThread.messages.slice(-8).map((m) => ({
            role: m.role,
            content: m.content,
          })),
          memories: state.memories,
          repoContext: getRepoContextSummary(),
        }),
      });
      const data = (await res.json()) as {
        reply?: string;
        codeBlock?: string;
        toolStatus?: string;
        error?: string;
      };
      if (!res.ok) {
        setErrorMsg(data.error || 'Inference request failed.');
      } else {
        appendMessage(threadId, {
          id: `a-${Date.now()}`,
          role: 'assistant',
          content: data.reply || 'Completed.',
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
          toolStatus: data.toolStatus || 'Tool: LocalContext · Completed',
          codeBlock: data.codeBlock,
          tokensPerSec: '46 tok/s',
        });
        addAuditEvent(`AI Chat · ${activeThread.title}`, 'Inference Completed', 'success');
      }
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setErrorMsg('Unable to reach ULTRON chat endpoint.');
      }
    } finally {
      setGenerating(false);
      abortRef.current = null;
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const val = input.trim();
    if (!val) return;
    const currentAttachment = attachment;
    setInput('');
    setAttachment(null);
    void sendPrompt(val, currentAttachment);
  };

  const handleRetryLast = () => {
    const lastUser = [...activeThread.messages].reverse().find((m) => m.role === 'user');
    if (lastUser) {
      void sendPrompt(lastUser.content, lastUser.attachment);
    }
  };

  const handleStop = () => {
    if (abortRef.current) {
      abortRef.current.abort();
      setGenerating(false);
    }
  };

  return (
    <div className="relative z-10 flex-1 flex flex-col min-w-0">
      <header className="sticky top-0 z-20 bg-dark-surface-container-low/70 pl-12 pr-gutter-xl lg:pl-gutter-xl py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
        <div className="flex items-center gap-gutter-md">
          <h1 className="font-headline text-headline-md text-dark-on-surface">AI Chat</h1>
          <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-dark-surface-container border border-success/40 text-success font-mono text-mono-sm">
            <span className="w-2 h-2 rounded-full bg-success" aria-hidden="true" />
            <span>ONLINE</span>
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-gutter-sm">
          {connectedRepo && (
            <span className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border border-success/40 font-mono text-mono-sm text-success">
              GitHub · {connectedRepo.repo.fullName}
            </span>
          )}
          <span className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border border-dark-outline-variant/40 font-mono text-mono-sm text-dark-primary">
            Llama-3.3-70B · Ollama
          </span>
          <span className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border border-dark-outline-variant/40 font-mono text-mono-sm text-dark-secondary">
            Mic Ready
          </span>
          <span className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border border-dark-tertiary/40 font-mono text-mono-sm text-dark-tertiary">
            Local-First
          </span>
        </div>
      </header>

      <main className="flex-1 grid grid-cols-1 lg:grid-cols-12 min-h-0">
        {/* Conversation History Rail */}
        <section className="lg:col-span-3 bg-dark-surface-container-lowest/75 p-gutter-md flex flex-col gap-gutter-md">
          <button
            type="button"
            onClick={() => createThread('New Local Session')}
            className="w-full py-gutter-sm px-gutter-md rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-lg flex items-center justify-center gap-gutter-xs cursor-pointer hover:bg-dark-primary hover:text-dark-on-primary transition-colors"
          >
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
              add
            </span>
            <span>New Conversation</span>
          </button>

          <div className="flex flex-col gap-gutter-xs">
            <span className="font-label text-label-sm text-dark-on-surface-variant uppercase tracking-wider px-gutter-xs">
              Recent Threads
            </span>
            {state.threads.map((thread) => {
              const selected = thread.id === activeThread.id;
              return (
                <button
                  key={thread.id}
                  type="button"
                  onClick={() => setActiveThread(thread.id)}
                  className={`text-left p-gutter-sm rounded flex flex-col gap-gutter-xs cursor-pointer transition-colors ${
                    selected
                      ? 'star-selected bg-dark-surface-container-high border'
                      : 'bg-dark-surface-container hover:bg-dark-surface-container-high/60'
                  }`}
                >
                  <span className="font-title text-title-md text-dark-on-surface truncate">
                    {thread.title}
                  </span>
                  <span
                    className={`font-mono text-mono-sm tabular-nums ${
                      selected ? 'text-dark-primary' : 'text-dark-on-surface-variant'
                    }`}
                  >
                    {thread.subtitle}
                  </span>
                </button>
              );
            })}
          </div>
        </section>

        {/* Chat Thread + Composer */}
        <section className="lg:col-span-9 flex flex-col justify-between p-gutter-xl gap-gutter-lg">
          <div className="flex flex-col gap-gutter-lg max-w-4xl">
            {activeThread.messages.length === 0 ? (
              <div className="p-gutter-xl rounded-md bg-dark-surface-container border border-dark-outline-variant/40 flex flex-col gap-gutter-xs">
                <span className="font-title text-title-md text-dark-primary">
                  Ready for local-first conversation
                </span>
                <p className="font-body text-body-md text-dark-on-surface-variant">
                  Ask about your workspace, attach a file for inspection, or query persistent memory nodes.
                </p>
              </div>
            ) : (
              activeThread.messages.map((msg) =>
                msg.role === 'user' ? (
                  <div key={msg.id} className="flex flex-col items-end gap-gutter-xs">
                    <div className="max-w-2xl p-gutter-md rounded-md bg-dark-surface-container-high border border-dark-secondary-container/50 text-dark-on-surface">
                      <p className="font-body text-body-md whitespace-pre-wrap">{msg.content}</p>
                      {msg.attachment && (
                        <div className="mt-gutter-sm p-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/40 flex items-center gap-gutter-sm">
                          <span
                            className="material-symbols-outlined text-[18px] text-dark-secondary"
                            aria-hidden="true"
                          >
                            description
                          </span>
                          <span className="font-mono text-mono-sm text-dark-on-surface">
                            {msg.attachment.name}
                          </span>
                        </div>
                      )}
                    </div>
                    <span className="font-mono text-mono-sm text-dark-on-surface-variant tabular-nums">
                      {msg.timestamp}
                    </span>
                  </div>
                ) : (
                  <div key={msg.id} className="flex flex-col items-start gap-gutter-sm">
                    <div className="max-w-3xl w-full p-gutter-lg rounded-md bg-dark-surface-container border border-dark-primary-container/30 flex flex-col gap-gutter-md">
                      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
                        <div className="flex items-center gap-gutter-sm">
                          <span
                            className="w-2.5 h-2.5 rounded-full bg-dark-primary-container"
                            aria-hidden="true"
                          />
                          <span className="font-title text-title-md text-dark-primary">ULTRON</span>
                        </div>
                        {msg.toolStatus && (
                          <span className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container-lowest border border-success/40 font-mono text-mono-sm text-success">
                            {msg.toolStatus}
                          </span>
                        )}
                      </div>
                      <p className="font-body text-body-md text-dark-on-surface text-pretty whitespace-pre-wrap">
                        {msg.content}
                      </p>
                      {msg.codeBlock && (
                        <pre className="p-gutter-md rounded bg-dark-surface-container-lowest border border-dark-outline-variant/40 font-mono text-mono-sm text-dark-secondary overflow-x-auto">
                          <code>{msg.codeBlock}</code>
                        </pre>
                      )}
                      <div className="flex items-center gap-gutter-sm">
                        <button
                          type="button"
                          onClick={handleRetryLast}
                          disabled={generating}
                          className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container-high border border-dark-outline-variant/40 font-label text-label-sm text-dark-on-surface-variant hover:text-dark-on-surface cursor-pointer"
                        >
                          Retry
                        </button>
                        <button
                          type="button"
                          onClick={handleStop}
                          disabled={!generating}
                          className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container-high border border-dark-outline-variant/40 font-label text-label-sm text-dark-on-surface-variant hover:text-dark-on-surface cursor-pointer disabled:opacity-50"
                        >
                          Stop Generation
                        </button>
                      </div>
                    </div>
                    <span className="font-mono text-mono-sm text-dark-on-surface-variant tabular-nums">
                      {msg.timestamp} · {msg.tokensPerSec || '44 tok/s'}
                    </span>
                  </div>
                )
              )
            )}

            {generating && (
              <div className="max-w-md p-gutter-md rounded-md bg-dark-surface-container border border-dark-primary-container/30 font-mono text-mono-sm text-dark-primary">
                Synthesizing local response...
              </div>
            )}

            {errorMsg && (
              <div className="max-w-xl p-gutter-md rounded-md bg-dark-error-container/30 border border-dark-error/40 font-mono text-mono-sm text-dark-error">
                {errorMsg}
              </div>
            )}
          </div>

          {/* Composer */}
          <div className="max-w-4xl w-full flex flex-col gap-gutter-xs">
            {attachment && (
              <div className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container-high flex items-center justify-between gap-gutter-sm max-w-sm">
                <span className="font-mono text-mono-sm text-dark-primary truncate">
                  Attached: {attachment.name}
                </span>
                <button
                  type="button"
                  onClick={() => setAttachment(null)}
                  className="font-mono text-mono-sm text-dark-error cursor-pointer"
                >
                  Remove
                </button>
              </div>
            )}
            <form
              onSubmit={handleSubmit}
              className="w-full flex items-center gap-gutter-sm p-gutter-sm rounded-md bg-dark-surface-container border border-dark-outline-variant/60"
            >
              <input
                ref={fileInputRef}
                type="file"
                accept=".txt,.md,.ts,.tsx,.py,.json,.js"
                className="hidden"
                onChange={handleAttachFile}
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                aria-label="Attach file"
                className="w-9 h-9 rounded bg-dark-surface-container-high text-dark-on-surface-variant hover:text-dark-on-surface flex items-center justify-center cursor-pointer shrink-0"
              >
                <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                  attach_file
                </span>
              </button>
              <button
                type="button"
                onClick={handleVoiceInput}
                aria-label="Voice input"
                className="w-9 h-9 rounded bg-dark-surface-container-high text-dark-primary flex items-center justify-center cursor-pointer shrink-0"
              >
                <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                  mic
                </span>
              </button>
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Message ULTRON (local-first)..."
                className="flex-1 bg-transparent border-none text-body-md text-dark-on-surface placeholder:text-dark-on-surface-variant focus:outline-none focus:ring-0"
              />
              <button
                type="submit"
                disabled={generating}
                className="px-gutter-lg py-gutter-sm rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-lg cursor-pointer hover:bg-dark-primary hover:text-dark-on-primary disabled:opacity-60 whitespace-nowrap"
              >
                Send
              </button>
            </form>
          </div>
        </section>
      </main>
    </div>
  );
}
