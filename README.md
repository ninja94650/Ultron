# ULTRON

A local, voice-first engineering and security assistant in the spirit of J.A.R.V.I.S. It hears
a double clap or a wake word, takes spoken or typed requests, runs a multi-agent build and
security-audit pipeline (LangGraph), inspects your screen, keeps reminders and memories, and
watches the workstation in the background.

## Features

- **Triggers:** double clap, optional "Ultron, …" wake word, push-to-talk, and conversation mode (no clap needed for follow-ups).
- **Speech:** Whisper transcription; text-to-speech via cloud or local voice, with barge-in.
- **Assistant brain:** offline intent router for instant commands, plus a tool-using LLM (Ollama first, cloud fallback).
- **Missions:** multi-agent pipeline (Scout, Architect, Full-Stack Developer, Security Engineer, Test Runner, Client Delivery) with security remediation loops.
- **Screen vision:** capture and analyse the screen in debug, UI, security or read modes.
- **Memory:** SQLite with embeddings (Ollama `nomic-embed-text`), lexical fallback, de-duplication, JSON backup and restore.
- **Reminders and timers:** persistent across restarts; missed reminders are announced at startup.
- **Sentinel:** warns about sustained CPU, memory, disk and battery problems, and about new listening ports.
- **Desktop:** system tray, Mission Control window, and a HUD with a status orb and chat log.
- **Action permissions:** risky missions, file changes and memory deletion show the exact tool request in the HUD with **Allow Once** and **Deny** controls. Approval is for that pending action only; there is no voice auto-run bypass.

## Requirements

- Python 3.10 or newer
- [Ollama](https://ollama.com) for local models (recommended)
- Linux: `libportaudio2` for audio. macOS and Windows need no extra system packages for the core install.
- Optional: a cloud API key (OpenAI-compatible) for chat, vision or speech

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-voice.txt   # optional: microphone and Whisper
pip install -e ".[live]"                 # optional: low-latency Gemini Live voice
cp .env.example ~/.ultron.env           # then edit it (outside synced project folders)
ollama pull nomic-embed-text          # optional: semantic memory search
ollama pull qwen2.5vl:7b                # optional: screen vision
python main.py --diagnostics            # systems check
python main.py
```

On Windows PowerShell, activate the environment with `.venv\Scripts\Activate.ps1`. If script
execution is restricted, run `.venv\Scripts\python.exe main.py` directly.
For PowerShell, copy the template with `Copy-Item .env.example "$HOME\.ultron.env"`. ULTRON loads
that private profile file first. By default, databases and generated runtime state are stored in
`~/.ultron/data` instead of inside the repository, which avoids syncing them with a OneDrive project
folder. Set `ULTRON_ENV_FILE` or `ULTRON_DATA_DIR` only when you intentionally want custom locations.

### Free Gemini chat model

The default `.env.example` uses Google's `gemini-3.1-flash-lite` as the primary chat model and
Groq's `openai/gpt-oss-20b` as an optional fallback. Both use the existing OpenAI-compatible client.
Create separate keys in [Google AI Studio](https://aistudio.google.com/apikey) and
[Groq Console](https://console.groq.com/keys), then put them in `CLOUD_API_KEY` and `GROQ_API_KEY`
in `~/.ultron.env` (PowerShell: `$HOME\.ultron.env`). ULTRON uses one configured provider per chat
by default. If only a Groq key is configured, Groq is used. To send a request to Groq after Gemini fails, set
`ULTRON_ALLOW_PROVIDER_FAILOVER=true`; that sends the same chat context to a second company. ULTRON
will not fall back to Ollama when `ASSISTANT_PROVIDER=cloud`.

For strictly free use, keep the Google project on its Free tier with billing disabled and keep Groq
on its Free plan; do not enable billing or upgrade. Free quotas vary and requests stop when a
provider's limits are reached. Gemini's free tier may use submitted content to improve Google's
products. Chat messages and saved context go to whichever online provider handles the request.
Screen vision remains set to local Ollama.

### Gemini Live voice

Install the optional `live` extra, add a fresh Google AI Studio key to `GEMINI_API_KEY` in `~/.ultron.env`,
then start ULTRON and press **Gemini Live (mic → Google)** in the HUD. ULTRON asks before each
session. While Live is active, microphone audio is streamed to Google and Gemini speaks back in
real time; talking over Gemini interrupts the current response. Press the same button again to
stop. Keep the project on the Free tier with billing disabled; the model's free quota can change
or run out. Google's free-tier terms say submitted content may be used to improve its products.
This mode does not send saved memories or screenshots, and it does not invoke ULTRON's desktop
tools. Use the normal Listen button for local Whisper transcription and the regular assistant.

[freeLLM.net](https://freellm.net/) is a changing directory of separate providers and models, not a
single API endpoint. ULTRON does not broadcast one prompt to all listed providers. To try another
OpenAI-compatible provider, configure its own key, base URL, and model in the `CLOUD_*` settings;
use one provider at a time and review its free quota and data policy first.

Or install as a command: `pip install -e ".[voice]"` then run `ultron`.

### Options

| Flag | Effect |
|---|---|
| `--diagnostics` | Check dependencies, microphone, Ollama models and configuration, then exit |
| `--no-voice` | Disable microphone and speech |
| `--no-sentinel` | Disable background monitoring |
| `--no-greeting` | Skip the startup greeting |

## Configuration

All settings are environment variables, documented in `.env.example`. Real environment variables
override the private environment file. Key settings:

- `ULTRON_HONORIFIC`, `ULTRON_USER_NAME`: how ULTRON addresses you
- `ASSISTANT_PROVIDER`, `OLLAMA_CHAT_MODEL`, `CLOUD_API_KEY`: model selection
- `VISION_PROVIDER=ollama`: keep screenshots on this machine
- `CLAP_THRESHOLD`: tune with `python -m triggers.clap_listener --calibrate`
- `ULTRON_ENV_FILE`: optional path to a private environment file (default `~/.ultron.env`, then legacy project `.env`)
- `ULTRON_DATA_DIR`: where databases and runtime state are stored (default `~/.ultron/data`)
- `ULTRON_LOG_LEVEL`: `DEBUG`, `INFO`, `WARNING`

**Existing installs:** if ULTRON already has files under the repository's `data/` folder, move that
folder to `~/.ultron/data` before upgrading, or set `ULTRON_DATA_DIR` to the existing location.
This preserves existing memories and runtime files while keeping them out of synced project folders.

## Development

```bash
pip install -r requirements.txt -r requirements-dev.txt
ruff check .
python -m unittest discover -s tests -t . -v
```

CI runs both on Python 3.10 and 3.12 (`.github/workflows/ci.yml`). The tests need no microphone,
display, Ollama or network.

## Layout

```
main.py               entry point, wiring, CLI
core/                 assistant brain, intent router, LLM client, scheduler, sentinel, persona, config, logging
tools/                tool registry, screen vision, mission-facing helpers
voice/                text-to-speech engine
triggers/             clap/voice listener, Tk UI (tray_ui.py), HUD
memory/               SQLite memory store with embeddings
tests/                unit and wiring tests
docs/                 upgrade notes and history
```

## Troubleshooting

- **Clap never triggers:** run `--calibrate`, then lower `CLAP_THRESHOLD` or `CLAP_MIN_CREST`.
- **Cuts you off mid-sentence:** raise `VOICE_SILENCE_SEC`.
- **"Microphone unavailable":** install `libportaudio2` (Linux) and check `--diagnostics`.
- **Assistant answers only built-in commands:** Ollama is not reachable or the chat model is not pulled.
- **Memory search is keyword-only:** `nomic-embed-text` is not pulled.

## Security

See [SECURITY.md](SECURITY.md) for the threat model and how to report issues.

## Status

Production candidate. Covered by automated tests (non-hardware logic). Not yet verified on real
microphones, speakers, displays or live model servers. Run the diagnostics and a short manual
session before relying on it.
