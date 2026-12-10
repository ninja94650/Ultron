import { useEffect, useRef, useState } from 'react';
import { UltronBotCore3D } from '../components/UltronBotCore3D';
import { useUltron } from '../store/ultronStore';

export function VoiceAssistantScreen() {
  const { botState, setBotState, state, addAuditEvent, getRepoContextSummary } = useUltron();
  const [listening, setListening] = useState(false);
  const [transcript, setTranscript] = useState(
    'Ready for push-to-talk or continuous acoustic command.'
  );
  const [responseText, setResponseText] = useState(
    'ULTRON acoustic array calibrated. Speak a query or test a command below.'
  );
  const [manualText, setManualText] = useState('');
  const waveCanvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = waveCanvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    let raf = 0;
    let phase = 0;
    const drawWave = () => {
      const w = canvas.width;
      const h = canvas.height;
      ctx.clearRect(0, 0, w, h);
      const amp =
        botState === 'speaking'
          ? 24
          : botState === 'listening'
            ? 18
            : botState === 'thinking'
              ? 12
              : 4;
      phase += botState === 'idle' ? 0.04 : 0.12;

      ctx.strokeStyle = botState === 'speaking' ? '#FF9E2C' : '#E4E4EE';
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      for (let x = 0; x <= w; x += 4) {
        const norm = x / w;
        const env = Math.sin(norm * Math.PI);
        const y =
          h / 2 +
          Math.sin(x * 0.04 + phase) * amp * env +
          Math.cos(x * 0.09 - phase * 1.4) * (amp * 0.4) * env;
        if (x === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
      raf = requestAnimationFrame(drawWave);
    };
    drawWave();
    return () => cancelAnimationFrame(raf);
  }, [botState]);

  const processVoiceQuery = async (spoken: string) => {
    setTranscript(spoken);
    setBotState('thinking');
    try {
      const res = await fetch('/api/ai/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: spoken,
          memories: state.memories,
          workflowStatus: state.workflowStatus,
          connectorsCount: state.connectors.filter((c) => c.status === 'Connected').length,
          repoContext: getRepoContextSummary(),
        }),
      });
      const data = (await res.json()) as { reply?: string; error?: string };
      const reply = data.reply || data.error || 'Command completed.';
      setResponseText(reply);
      setBotState('speaking');
      addAuditEvent(`Voice · "${spoken.slice(0, 36)}"`, 'Local Voice Assistant', 'success');

      if (state.settings.voiceTtsEnabled && 'speechSynthesis' in window) {
        try {
          window.speechSynthesis.cancel();
          const utter = new SpeechSynthesisUtterance(reply);
          utter.rate = 1.04;
          utter.onend = () => setBotState('idle');
          window.speechSynthesis.speak(utter);
          return;
        } catch {
          // ignore
        }
      }
      window.setTimeout(() => setBotState('idle'), 1800);
    } catch {
      setResponseText('Unable to reach ULTRON inference endpoint.');
      setBotState('idle');
    }
  };

  const toggleMic = () => {
    if (listening) {
      setListening(false);
      setBotState('idle');
      return;
    }

    setListening(true);
    setBotState('listening');
    setTranscript('Listening to microphone input...');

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
          setListening(false);
          if (text) void processVoiceQuery(text);
          else setBotState('idle');
        };
        rec.onerror = () => {
          setListening(false);
          setBotState('idle');
        };
        rec.onend = () => {
          setListening(false);
        };
        rec.start();
        return;
      } catch {
        // fallback below
      }
    }

    window.setTimeout(() => {
      setListening(false);
      void processVoiceQuery('What pending approvals require my attention?');
    }, 1100);
  };

  const handleManualSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualText.trim()) return;
    const q = manualText.trim();
    setManualText('');
    void processVoiceQuery(q);
  };

  return (
    <div className="relative z-10 flex-1 flex flex-col min-w-0">
      <header className="sticky top-0 z-20 bg-dark-surface-container-low/90 border-b border-dark-outline-variant/40 pl-12 pr-gutter-xl lg:pl-gutter-xl py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
        <div className="flex items-center gap-gutter-md">
          <h1 className="font-headline text-headline-md text-dark-on-surface">Voice Assistant</h1>
          <span className="px-gutter-sm py-gutter-xs rounded-full bg-dark-surface-container border border-dark-primary/40 text-dark-primary font-mono text-mono-sm uppercase">
            {botState}
          </span>
        </div>
        <span className="font-mono text-mono-sm text-dark-on-surface-variant">
          Wake Shortcut: {state.settings.wakeShortcut}
        </span>
      </header>

      <main className="flex-1 p-gutter-xl grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
        <section className="lg:col-span-8 rounded-lg bg-dark-surface-container-lowest border border-dark-primary-container/30 p-gutter-xl flex flex-col items-center gap-gutter-lg">
          <div className="w-72 h-64 flex items-center justify-center">
            <UltronBotCore3D botState={botState} variant="compact" />
          </div>

          <canvas
            ref={waveCanvasRef}
            width={520}
            height={72}
            className="w-full max-w-lg h-18 rounded bg-dark-surface-container/60"
            aria-label="Live acoustic waveform"
          />

          <div className="flex flex-wrap items-center justify-center gap-gutter-md">
            <button
              type="button"
              onClick={toggleMic}
              className={`px-gutter-xl py-gutter-sm rounded-full font-label text-label-lg flex items-center gap-gutter-sm cursor-pointer transition-colors ${
                listening
                  ? 'star-selected bg-neon-amber/20 text-neon-amber'
                  : 'star-selected bg-dark-primary-container text-dark-on-primary-container'
              }`}
            >
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">
                {listening ? 'stop' : 'mic'}
              </span>
              <span>{listening ? 'Stop Listening' : 'Push to Talk'}</span>
            </button>
          </div>

          <form
            onSubmit={handleManualSubmit}
            className="w-full max-w-xl flex items-center gap-gutter-sm p-gutter-sm rounded-md bg-dark-surface-container"
          >
            <input
              type="text"
              value={manualText}
              onChange={(e) => setManualText(e.target.value)}
              placeholder="Or type a voice query to vocalize..."
              className="flex-1 bg-transparent border-none text-body-md text-dark-on-surface placeholder:text-dark-on-surface-variant focus:outline-none focus:ring-0"
            />
            <button
              type="submit"
              className="px-gutter-md py-gutter-xs rounded bg-dark-surface-container-high text-dark-primary font-label text-label-sm cursor-pointer"
            >
              Speak
            </button>
          </form>
        </section>

        <aside className="lg:col-span-4 flex flex-col gap-gutter-lg">
          <section className="rounded-md bg-dark-surface-container-low p-gutter-lg flex flex-col gap-gutter-sm">
            <h2 className="font-headline text-headline-md text-dark-primary">Transcript</h2>
            <p className="font-mono text-mono-sm text-dark-on-surface text-pretty">{transcript}</p>
          </section>

          <section className="rounded-md bg-dark-surface-container-low p-gutter-lg flex flex-col gap-gutter-sm">
            <h2 className="font-headline text-headline-md text-dark-secondary">ULTRON Vocal Output</h2>
            <p className="font-body text-body-md text-dark-on-surface text-pretty">{responseText}</p>
          </section>
        </aside>
      </main>
    </div>
  );
}
