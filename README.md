# ULTRON

ULTRON is a Windows desktop assistant with a Python engine and Electron shell.

## Windows installer

The installer is built by GitHub Actions on a tagged release. The build bundles the Python engine with PyInstaller, then packages that engine and the Electron desktop shell into the NSIS installer. A user does not need to install Python, Node.js, or create a virtual environment.

The installer is **not ready to publish until the Windows packaging workflow passes**. Do not create a release tag just to test the build.

## Development

Requirements: Python 3.12 and Node.js 22.

```powershell
python -m pip install -r requirements.txt -r requirements-voice.txt -r requirements-live.txt pyinstaller
./desktop/scripts/build-engine.ps1
cd desktop
npm install
npm test
npx electron-builder --win nsis --publish never
```

The bundled engine is written to `desktop/engine-build/`; the installer is written to `desktop/dist/`.

## Model and privacy defaults

- ULTRON uses cloud-only inference. Local LLM backends are not supported.
- The shared model gateway accepts only OpenRouter's free-only router or exact provider:model entries in `ULTRON_FREE_MODEL_ALLOWLIST`. No paid default model is selected.
- Provider failover is disabled by default. If the primary free provider is rate-limited or its quota is exhausted, ULTRON stops instead of switching accounts/providers.
- No API key is bundled. Store credentials in Windows Credential Manager with `python -m core.secret_store set OPENROUTER_API_KEY` (or another supported provider key). Environment variables are development/CI overrides only.
- A client-side setting cannot verify a provider's billing status. For a strict ₹0 limit, disable billing/overages at the provider and use only its free quota.
- Phone access is not enabled by default. Do not expose the remote server to the public internet; enable it only after reviewing the pairing, TLS and network configuration.
- Microphone transcription is processed locally. Gemini Live and screen analysis require explicit consent and a configured, allowlisted free model; both remain unavailable when those conditions are not met.

## Update status

The GitHub updater must not embed a personal access token in the installed application. Automatic updates for this private repository remain disabled until a secure authenticated update distribution is implemented. Download releases only through an authenticated GitHub session.

## Security

Keep credentials in the OS user's private profile, review permissions before granting tool actions, and do not run ULTRON with administrator privileges unless a specific task requires it.

## Mission Control architecture

Mission Control is the shared execution and safety shell for ULTRON. Developer Studio remains a primary workspace within it. The foundation adds:

- Assist and Safe operating modes with backend-enforced four-tier Guardian permissions.
- LangGraph interrupt/resume for approval-required actions and SQLite checkpoints.
- An append-only, hash-chained local audit log.
- An authenticated loopback-only FastAPI/WebSocket service.
- A global STOP on Escape and in the Windows system tray.
- A ₹0 hard block for positive estimated tool costs and explicit one-use consent for sensitive capture/transmission.

See [docs/MISSION_CONTROL_ARCHITECTURE.md](docs/MISSION_CONTROL_ARCHITECTURE.md) for the architecture, API contract, implementation boundaries and remaining integration work.

**Foundation status:** the registry currently exposes only a local status tool. Developer Studio's sample editor remains preview data until real project access and code tools are connected. The older Python HUD/tool path has not yet been migrated to this Guardian registry; the packaged Electron launcher starts the new API-only mode. Generated tests are not executed on the host until a disposable sandbox runner exists. This milestone does not enable arbitrary shell, browser automation, desktop control, MCP execution, voice confirmation or public remote access.
