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

## Start on Windows (from a repository checkout)

1. Install Python 3.10+ and Node.js LTS.
2. Open PowerShell in the repository root.
3. Run `powershell -ExecutionPolicy Bypass -File .\\scripts\\run_ultron_windows.ps1`.
4. Store provider credentials using ULTRON's OS secret-store flow. Do not paste keys into the UI or commit `.env`.
5. The launcher creates `.venv`, installs the Python/voice dependencies, installs Electron dependencies and starts ULTRON.

The first install downloads dependencies and may take several minutes. The launcher does not enable Windows auto-start automatically.

## Background mode

Closing the ULTRON window hides it to the Windows system tray; it does not stop the engine. Use the tray icon to reopen ULTRON or choose **Quit ULTRON** to stop the engine. The tray menu includes an optional **Start with Windows** switch; it is off by default. Microphone and screen sharing do not start automatically when ULTRON launches.

## Phone companion status

A secure phone companion is not implemented in this branch yet. Do not expose the existing optional hologram HTTP dashboard to the public internet. The phone client needs authenticated pairing and encrypted transport before remote access is enabled.

## Implemented in this development shell

Secure local process boundary, existing assistant/tool loop, chat, mission launch and progress, telemetry, memory controls, explicit one-shot screen-analysis consent, local Whisper push-to-talk with spoken local TTS replies, opt-in Gemini Live full-duplex conversation, tray background lifecycle and optional Windows startup.

This is not yet a signed/self-contained installer: electron-builder currently packages the Electron renderer, but a production installer still needs a bundled Python runtime and verified dependency payload. Do not distribute this development build as a finished product.
