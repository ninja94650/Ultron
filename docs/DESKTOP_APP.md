# Electron Desktop Shell

## Architecture

The Electron main process owns the window and starts one private Python child process. The Python process imports the existing ULTRON assistant, model gateway, memory store, mission graph, scheduler, Sentinel, skills manager and Guardian-protected tools.

Renderer -> narrow preload API -> allowlisted IPC -> Electron main -> JSON-lines stdio -> Python bridge.

The bridge does not open an HTTP or TCP listener. Renderer code has no Node integration and cannot import filesystem, process, shell, or network APIs. New commands must be explicitly added to both the preload and main-process allowlists.

## Data and permission boundaries

- Chat requests use the existing UltronAssistant and ChatLLM, so tool calls continue through the current tool registry and its approval flow.
- The Python process forces ULTRON_MAX_SPEND=0. LLMGateway remains the only model inference path. There is no Ollama or local LLM fallback.
- Push-to-talk captures a short microphone sample locally and uses optional faster-whisper for local speech recognition. The resulting text is sent to the existing cloud-only assistant gateway.
- Screen analysis requires a one-shot confirmation in the UI because screenshots are transmitted to a cloud vision provider. Provider eligibility and privacy settings are still enforced by LLMGateway.
- Browser automation continues to use the existing ephemeral BrowserController. No persistent profile is created by this shell.
- Desktop control is disabled by default. The bridge does not create an alternate desktop-control API; existing tools and Guardian approvals remain authoritative.
- Memory is stored in the existing local SQLite store. Destructive deletion requires a separate confirmation flag at the bridge boundary.
- Mission requests invoke the existing LangGraph pipeline in a background thread and emit progress/result events.

## Development status

Implemented: hardened Electron window, CSP, context isolation, sandbox, preload bridge, bounded JSON-lines protocol, assistant chat, mission launch/results, periodic system telemetry, memory listing/saving/confirmed deletion, one-shot screen consent, local Whisper push-to-talk with local TTS replies, opt-in full-duplex Gemini Live conversation, and graceful Python service shutdown.

Not yet complete: Guardian-routed tool calling directly from Gemini Live conversations, wake-word lifecycle, visual target highlighting/pointing, settings and provider management screens, persistent user-configurable memory controls, installer bundling of Python and dependencies, Windows signing, auto-update, and end-to-end hardware testing.

The Electron builder configuration currently creates a renderer package/installer shell only. It must not be represented as a self-contained production installer until Python runtime bundling, dependency installation, Windows microphone/screen permissions, process cleanup, and clean-machine installation have been verified.
