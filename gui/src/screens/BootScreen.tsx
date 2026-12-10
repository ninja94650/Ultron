import { useEffect, useRef, useState } from 'react';
import { QuickNavPanel } from '../components/QuickNavPanel';
import { UltronBotCore3D } from '../components/UltronBotCore3D';
import { UltronLogo } from '../components/UltronLogo';
import { useUltron } from '../store/ultronStore';
import type { BotState } from '../types/ultron';

const STATE_MSGS: Record<BotState, string> = {
  booting: 'Initializing 3D Neural Matrix...',
  idle: 'ULTRON Core Standby · Ready for command',
  listening: 'Listening · Acoustic array active',
  thinking: 'Synthesizing local context & tool graph...',
  speaking: 'Vocalizing response · Local TTS',
};

const BOT_STATES: Array<{ id: BotState; label: string }> = [
  { id: 'booting', label: 'Booting' },
  { id: 'idle', label: 'Idle' },
  { id: 'listening', label: 'Listening' },
  { id: 'thinking', label: 'Thinking' },
  { id: 'speaking', label: 'Speaking' },
];

export function BootScreen() {
  const { botState, setBotState, setScreen, state, addAuditEvent } = useUltron();
  const [progress, setProgress] = useState(78);
  const [stageMsg, setStageMsg] = useState(STATE_MSGS[botState]);
  const [voiceReady, setVoiceReady] = useState('Calibrating');
  const anchorRef = useRef<HTMLDivElement | null>(null);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    setStageMsg(STATE_MSGS[botState]);
  }, [botState]);

  useEffect(() => {
    return () => {
      if (timerRef.current) window.clearInterval(timerRef.current);
    };
  }, []);

  const handleStateChange = (next: BotState) => {
    setBotState(next);
    setStageMsg(STATE_MSGS[next]);
  };

  const handleReplayBoot = () => {
    if (timerRef.current) window.clearInterval(timerRef.current);
    setBotState('booting');
    setProgress(12);
    setVoiceReady('Calibrating');
    setStageMsg('Initializing 3D Neural Matrix...');

    timerRef.current = window.setInterval(() => {
      setProgress((prev) => {
        const next = Math.min(100, prev + 11);
        if (next >= 100) {
          if (timerRef.current) window.clearInterval(timerRef.current);
          setStageMsg('ULTRON Core Online · All systems nominal');
          setVoiceReady('Ready');
          addAuditEvent('Boot · Neural Matrix calibrated', '100% Nominal', 'success');
        }
        return next;
      });
    }, 120);
  };

  const memoryCount = 1282 + state.memories.length;

  return (
    <div className="min-h-screen flex flex-col justify-between bg-transparent p-gutter-xl relative overflow-hidden">
      <UltronBotCore3D botState={botState} variant="fullscreen" anchorRef={anchorRef} />

      {/* Top HUD Framing Bar */}
      <header className="relative z-20 flex flex-wrap items-start justify-between gap-gutter-md border-b border-dark-outline-variant/50 pb-gutter-md">
        <div className="flex flex-col items-start gap-gutter-sm">
          <div className="flex items-center gap-gutter-md">
            <UltronLogo sizeClass="w-9 h-9" />
            <div className="flex flex-col">
              <h1 className="font-headline text-headline-md text-dark-on-surface tracking-wide">
                ULTRON CORE · BOOT SEQUENCE
              </h1>
              <span className="font-mono text-mono-sm text-dark-primary tabular-nums">
                LOCAL OS v2.4 · ZERO-TRUST SANDBOX
              </span>
            </div>
          </div>

          <QuickNavPanel />
        </div>

        {/* Interactive Bot State Switcher */}
        <div
          className="flex flex-wrap items-center gap-gutter-xs p-gutter-xs rounded bg-dark-surface-container border border-dark-outline-variant/50"
          role="group"
          aria-label="Bot animation state"
        >
          {BOT_STATES.map((st) => {
            const active = botState === st.id;
            return (
              <button
                key={st.id}
                type="button"
                onClick={() => handleStateChange(st.id)}
                className={`px-gutter-md py-gutter-xs rounded-sm font-mono text-mono-sm cursor-pointer transition-colors ${
                  active
                    ? 'star-selected bg-dark-primary-container text-dark-on-primary-container border border-dark-primary/60 font-medium'
                    : 'text-dark-on-surface-variant hover:text-dark-primary'
                }`}
              >
                {st.label}
              </button>
            );
          })}
        </div>
      </header>

      {/* Center 3D Orange Holographic Bot Core Stage */}
      <main className="relative z-10 flex-1 flex flex-col items-center justify-center gap-gutter-lg py-gutter-md">
        <div
          ref={anchorRef}
          id="bot-stage-anchor"
          className="relative w-full max-w-2xl h-[380px] sm:h-[440px] flex items-center justify-center pointer-events-none"
        >
          <div className="pointer-events-none absolute inset-4 border border-dark-primary/15 rounded-lg" />
          <div className="pointer-events-none absolute top-4 left-4 w-6 h-6 border-t-2 border-l-2 border-dark-primary/50" />
          <div className="pointer-events-none absolute top-4 right-4 w-6 h-6 border-t-2 border-r-2 border-dark-primary/50" />
          <div className="pointer-events-none absolute bottom-4 left-4 w-6 h-6 border-b-2 border-l-2 border-dark-primary/50" />
          <div className="pointer-events-none absolute bottom-4 right-4 w-6 h-6 border-b-2 border-r-2 border-dark-primary/50" />
        </div>

        {/* Boot Progress & Live Status */}
        <div className="w-full max-w-xl flex flex-col gap-gutter-sm">
          <div className="flex items-center justify-between gap-gutter-md">
            <span className="font-mono text-mono-md text-dark-primary">{stageMsg}</span>
            <span className="font-mono text-mono-md text-dark-on-surface tabular-nums">
              {progress}%
            </span>
          </div>

          <div className="w-full h-2 rounded-full bg-dark-surface-container border border-dark-outline-variant/50 overflow-hidden">
            <div
              className="h-full bg-neon-amber/80 rounded-full transition-all duration-150"
              style={{ width: `${progress}%` }}
            />
          </div>

          {/* 4 Subsystem Checkpoints */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-gutter-sm pt-gutter-xs">
            <div className="p-gutter-sm rounded bg-dark-surface-container border border-dark-primary/40 flex flex-col gap-gutter-xs">
              <span className="font-mono text-mono-sm text-dark-primary">01 · IPC</span>
              <span className="font-label text-label-sm text-dark-on-surface">Bridge Ready</span>
            </div>
            <div className="p-gutter-sm rounded bg-dark-surface-container border border-dark-primary/40 flex flex-col gap-gutter-xs">
              <span className="font-mono text-mono-sm text-dark-primary">02 · LLM</span>
              <span className="font-label text-label-sm text-dark-on-surface">Llama-3.3-70B</span>
            </div>
            <div className="p-gutter-sm rounded bg-dark-surface-container border border-dark-primary/40 flex flex-col gap-gutter-xs">
              <span className="font-mono text-mono-sm text-dark-primary">03 · VAULT</span>
              <span className="font-label text-label-sm text-dark-on-surface tabular-nums">
                {memoryCount.toLocaleString()} Nodes
              </span>
            </div>
            <div className="p-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/50 flex flex-col gap-gutter-xs">
              <span className="font-mono text-mono-sm text-dark-on-surface-variant">04 · VOICE</span>
              <span className="font-label text-label-sm text-dark-on-surface">{voiceReady}</span>
            </div>
          </div>
        </div>
      </main>

      {/* Bottom HUD Bar */}
      <footer className="relative z-10 flex flex-wrap items-center justify-between gap-gutter-md border-t border-dark-outline-variant/50 pt-gutter-md">
        <div className="flex flex-wrap items-center gap-gutter-md">
          <span className="font-mono text-mono-sm text-dark-on-surface-variant">
            BOT MODE:{' '}
            <strong className="text-dark-primary font-medium uppercase">{botState}</strong>
          </span>
          <span className="font-mono text-mono-sm text-dark-on-surface-variant">
            LOCAL INFERENCE · NO CLOUD TELEMETRY
          </span>
        </div>

        <div className="flex items-center gap-gutter-sm">
          <button
            type="button"
            onClick={handleReplayBoot}
            className="px-gutter-md py-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/60 text-dark-primary font-label text-label-lg hover:bg-dark-surface-container-high cursor-pointer whitespace-nowrap"
          >
            Replay Boot
          </button>
          <button
            type="button"
            onClick={() => {
              setBotState('idle');
              setScreen('command-center');
            }}
            className="star-selected px-gutter-lg py-gutter-sm rounded bg-dark-primary-container text-dark-on-primary-container border border-dark-primary/60 font-label text-label-lg font-semibold flex items-center gap-gutter-xs cursor-pointer whitespace-nowrap"
          >
            <span>Enter Command Center</span>
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
              arrow_forward
            </span>
          </button>
        </div>
      </footer>
    </div>
  );
}
