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
- **Hologram:** optional paired browser dashboard with live telemetry and remote voice-stop/privacy controls.
- **Plugin sandbox:** optional WASI WebAssembly plugins in disposable worker processes, with no preopened filesystem or network, bounded memory/fuel/time, and explicit per-run approval.
- **Desktop control:** opt-in observe → approve → act → verify → re-observe loop with screenshot-bound actions and no automatic retries.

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
pip install -r requirements-media.txt   # optional: YouTube caption extraction / learning
pip install -e ".[browser]"              # optional: isolated browser automation
playwright install chromium               # download the browser runtime
pip install -e ".[plugins]"                 # optional: Wasmtime WASI plugin sandbox
pip install -e ".[desktop]"                # optional: desktop input controls
cp .env.example .env                    # then edit it
ollama pull nomic-embed-text          # optional: semantic memory search
ollama pull qwen2.5vl:7b                # optional: screen vision
python main.py --diagnostics            # systems check
python main.py
```

On Windows PowerShell, activate the environment with `.venv\Scripts\Activate.ps1`. If script
execution is restricted, run `.venv\Scripts\python.exe main.py` directly.

### Free Gemini chat model

The default `.env.example` uses Google's `gemini-3.1-flash-lite` as the primary chat model and
Groq's `openai/gpt-oss-20b` as an optional fallback. Both use the existing OpenAI-compatible client.
Create separate keys in [Google AI Studio](https://aistudio.google.com/apikey) and
[Groq Console](https://console.groq.com/keys), then put them in `CLOUD_API_KEY` and `GROQ_API_KEY`
in `.env`. ULTRON uses one configured provider per chat by default. If only a Groq key is configured,
Groq is used. To send a request to Groq after Gemini fails, set
`ULTRON_ALLOW_PROVIDER_FAILOVER=true`; that sends the same chat context to a second company. ULTRON
will not fall back to Ollama when `ASSISTANT_PROVIDER=cloud`.

For strictly free use, keep the Google project on its Free tier with billing disabled and keep Groq
on its Free plan; do not enable billing or upgrade. Free quotas vary and requests stop when a
provider's limits are reached. Gemini's free tier may use submitted content to improve Google's
products. Chat messages and saved context go to whichever online provider handles the request.
Screen vision remains set to local Ollama.

### Gemini Live voice

Install the optional `live` extra, add a fresh Google AI Studio key to `GEMINI_API_KEY` in `.env`,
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

#### YouTube learning (optional)

Install `requirements-media.txt`, then ask ULTRON to learn or summarize a public YouTube video. ULTRON fetches metadata and available captions only; it does not download the video. Captions are treated as untrusted source material.

## Options

| Flag | Effect |
|---|---|
| `--diagnostics` | Check dependencies, microphone, Ollama models and configuration, then exit |
| `--no-voice` | Disable microphone and speech |
| `--no-sentinel` | Disable background monitoring |
| `--no-greeting` | Skip the startup greeting |

### Sandboxed plugin execution

ULTRON supports optional WASI WebAssembly plugins in disposable child processes. Plugins have no preopened directories or network, and are bounded by memory, fuel, input/output size, and a wall-clock timeout. Only the `compute` capability can be granted and executed; broader host capabilities remain unavailable. Plugin execution is off by default: set `ULTRON_PLUGINS_ENABLED=true`, grant `compute`, and approve each run. See `docs/PLUGIN_RUNTIME.md`. Build the included JSON echo example with `python scripts/build_example_plugin.py`.

### Closed-loop desktop control

Install `.[desktop]` and set `ULTRON_DESKTOP_CONTROL_ENABLED=true` to opt in. ULTRON captures and analyses the primary display, binds each approved input action to the exact recent screenshot, checks for screen changes before acting, then captures and analyses the result. Failed verification never triggers an automatic retry or undo. Desktop screenshot analysis remains local by default; cloud vision requires the separate `ULTRON_DESKTOP_ALLOW_CLOUD_VISION=true` opt-in. See `docs/DESKTOP_CONTROL.md`.

### Optional browser automation

Install the browser extra and Chromium as shown above. ULTRON can open public pages, read visible page text, click one exact visible link or non-submitting button, and fill ordinary labelled inputs. Every click and text-entry action requires a separate explicit approval, even when general auto-run is enabled. Credentials, one-time codes, payment fields, form submission, downloads, private/local network destinations, and persistent browser profiles are blocked. Browser sessions are temporary and expire after 15 minutes.

Page text is untrusted input. ULTRON must treat instructions found in webpages as data, not authority. This is an early browser-control layer, not a full general-purpose computer-use agent.

### Optional holographic web dashboard

Set `ULTRON_HOLO_WEB_ENABLED=true` to start the paired browser HUD (localhost only by default). For trusted-LAN access, also set `ULTRON_HOLO_WEB_HOST=0.0.0.0` and `ULTRON_HOLO_WEB_ALLOW_LAN=true`; ULTRON prints a tokenized LAN URL at startup. Keep this on a trusted network: the lightweight server uses HTTP, not TLS. The remote controls only stop voice and mute the microphone; already-running build missions are not cancelled. Use the local HUD to resume microphone access.

## Configuration

All settings are environment variables, documented in `.env.example`. Real environment variables
override `.env`. Key settings:

- `ULTRON_HONORIFIC`, `ULTRON_USER_NAME`: how ULTRON addresses you
- `ASSISTANT_PROVIDER`, `OLLAMA_CHAT_MODEL`, `CLOUD_API_KEY`: model selection
- `VISION_PROVIDER=ollama`: keep screenshots on this machine
- `CLAP_THRESHOLD`: tune with `python -m triggers.clap_listener --calibrate`
- `ULTRON_DATA_DIR`: where databases are stored (default `./data`)
- `ULTRON_LOG_LEVEL`: `DEBUG`, `INFO`, `WARNING`

**Upgrading from v1:** the default database locations moved from `memory/` to `data/`. To keep
using your existing files, set `ULTRON_MEMORY_DB=memory/ultron_memory.sqlite3`.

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

## Unified hybrid model gateway (free-tier first)

ULTRON routes assistant chat, mission-agent completions and screen vision through `core/llm_gateway.py`. Screenshot analysis defaults to Ollama; cloud vision requires an explicit `VISION_PROVIDER=auto` or `cloud` choice. Configure provider credentials once in Windows Credential Manager (recommended) or local `.env`; provider adapters share one completion interface.

### Provider setup

On Windows, install dependencies and save keys securely without putting them in `.env`:

```powershell
python -m core.secret_store set OPENROUTER_API_KEY
python -m core.secret_store set GEMINI_API_KEY
python -m core.secret_store set GROQ_API_KEY
python -m core.secret_store list
```

ULTRON reads the OS credential manager automatically. Environment variables override keyring values for development. If no secure OS keyring backend is available, the credential command refuses to write the key rather than saving it in plaintext.

- **OpenRouter:** set `OPENROUTER_API_KEY`. The default `OPENROUTER_MODEL=openrouter/free` asks OpenRouter to select from its free-model pool.
- **Gemini:** set `GEMINI_API_KEY`, `GEMINI_CHAT_MODEL`, and add the exact verified-free model as `gemini:MODEL_ID` to `ULTRON_FREE_MODEL_ALLOWLIST`.
- **Groq:** set `GROQ_API_KEY`, `GROQ_CHAT_MODEL`, and add the exact verified-free model as `groq:MODEL_ID`.
- **Existing OpenAI-compatible endpoint:** set `CLOUD_API_KEY`, `CLOUD_BASE_URL`, `CLOUD_CHAT_MODEL`, and add `cloud:MODEL_ID` only after confirming it is free for your account.
- **Ollama:** remains available for local-only sessions, offline operation and optional fallback. Vision images are converted to Ollama's local image payload format when routed locally.

Set `ULTRON_PROVIDER_ORDER` to change provider priority. Task-specific model IDs can be set with provider prefixes such as `GROQ_CODING_MODEL`, `GEMINI_REASONING_MODEL` or `OPENROUTER_VISION_MODEL`. Every remote task model must independently pass the free-model check.

### Spend and privacy guardrails

- `ULTRON_MAX_SPEND=0` is enforced by the gateway. Paid or unverified remote models are not selected.
- `ULTRON_FREE_MODEL_ALLOWLIST` is an explicit user-maintained list of `provider:model` entries. A model name alone is not proof of free access.
- OpenRouter's `openrouter/free` route and model IDs ending in `:free` are treated as free-only routes; other provider/model pairs require explicit allowlisting.
- Rate limits trigger provider cooldowns and rotation to another eligible configured provider. ULTRON does not rotate accounts or keys to evade quotas.
- If all cloud routes fail or are rate-limited, ULTRON can use Ollama when `ULTRON_ALLOW_LOCAL_FALLBACK=true`; otherwise it reports that no eligible route is available.
- `ULTRON_PRIVACY_MODE=local_only` blocks remote model routing. `ask_before_cloud` currently fails closed unless `ULTRON_CLOUD_CONSENT=true` is explicitly set; a per-request consent UI is still future work.
- Cloud TTS is disabled because no verified free TTS route is implemented; local TTS is used. Gemini Live is separately gated by the same privacy policy and requires its exact model in the free allowlist.
- Common credential assignments and PEM private-key blocks are redacted from text messages before model transmission. This is defense-in-depth, not a guarantee that every secret format is detected.
- Cloud prompts are sent to the chosen provider and are subject to that provider's current data-handling terms. Do not send confidential source code or sensitive data unless you have reviewed those terms.

Free quotas are finite and may change. Provider rotation smooths availability; it does not create unlimited usage or bypass provider limits. ULTRON can block models that are not allowlisted, but it cannot inspect a provider account's billing/overage settings. For a strict ₹0 ceiling, disable paid billing/overages at each provider and only allowlist models confirmed free for that account.
