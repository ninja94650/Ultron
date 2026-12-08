# ULTRON Desktop (development build)

A private Electron shell around the existing Python ULTRON engine. This is a local Windows desktop application, not a hosted website.

## Security and cost policy
- Model inference stays cloud-only through ULTRON's existing LLMGateway.
- ULTRON_MAX_SPEND is forced to 0. Only provider/model routes already verified as free by the gateway can run. Disable provider billing and overages in provider account settings as well.
- No Ollama, local LLM, local embeddings, paid fallback, account rotation or quota evasion.
- Renderer uses context isolation, sandboxing, no Node integration, restrictive CSP and a narrow preload API.
- Electron communicates with Python through private child-process JSON Lines over stdio; no local HTTP/TCP listener is opened.
- Existing browser controller remains ephemeral; no persistent browser profile is added.
- Screen capture is off by default and asks before each screenshot is sent to cloud vision.
- Guardian approvals remain in force. Desktop control remains disabled by default.
- Push-to-talk uses optional local Whisper speech recognition and local TTS for spoken assistant replies. This is local ASR/TTS, not local LLM inference. The first push-to-talk use may download the selected Whisper model to the local cache.
- An optional Gemini Live mode streams microphone audio to Google only after an explicit per-session confirmation. It is conversational audio mode; tool actions still go through the normal ULTRON assistant flow via push-to-talk/text.

## Windows development setup
1. Create and activate the Python virtual environment.
2. Install the repository and extras: pip install -e .
3. Install voice dependencies: pip install -r requirements-live.txt and pip install -r requirements-voice.txt.
4. Install desktop dependencies: pip install -r requirements-desktop.txt and pip install faster-whisper.
5. Install Node.js LTS. From this folder run npm install, then npm run dev.

Set provider credentials using the existing OS secret-store setup. Never paste keys into the UI or commit .env.

## Implemented in this development shell
Secure local process boundary, existing assistant/tool loop, chat, mission pipeline, telemetry, memory controls, explicit one-shot screen-analysis consent, local Whisper push-to-talk with spoken local TTS replies, and opt-in Gemini Live full-duplex conversation.

The existing Python/Tk UI remains available as a fallback. This is not yet a signed/self-contained installer: electron-builder packages the Electron renderer, but a production installer still needs a bundled Python runtime and verified dependency payload. Do not distribute this development build as a finished product.
