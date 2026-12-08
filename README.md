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

- The packaged Windows launcher forces `ASSISTANT_PROVIDER=cloud` and disables provider failover. It does not select Ollama.
- No API key is bundled. Configure credentials in the private `%USERPROFILE%\.ultron.env` file; never commit secrets.
- Cloud inference can incur charges if the provider account has billing enabled. A client-side setting cannot verify a provider's billing status. For a strict ₹0 limit, disable billing/overages at the provider and use only its free quota; stop when that quota is exhausted.
- Phone access is not enabled by default. Do not expose the remote server to the public internet; enable it only after reviewing the pairing, TLS and network configuration.
- Microphone transcription is processed locally. Cloud voice sessions and any cloud screen-analysis feature must be explicitly started by the user.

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

**Foundation status:** the registry currently exposes only a local status tool. Developer Studio's sample editor remains preview data until real project access and code tools are connected. This milestone does not enable arbitrary shell, browser automation, desktop control, MCP execution, voice confirmation or public remote access.
