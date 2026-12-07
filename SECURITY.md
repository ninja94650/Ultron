# Security policy

ULTRON can open applications, read the clipboard, capture the screen, and start build
missions. Treat it as privileged software.

## Reporting a vulnerability

Do not open a public issue. Report privately to the maintainer with steps to reproduce,
affected version, and impact. Expect an acknowledgement within 5 working days.

## Built-in safeguards

- Application launching uses a fixed allow-list. Speech and model output never become shell strings.
- Only `http` and `https` URLs are opened.
- Risky tools (`start_mission`, `forget`) need explicit confirmation, always after untrusted
  content (clipboard, screen, web) has been read in the same turn.
- `VISION_PROVIDER=ollama` keeps screenshots on the local machine.
- The wake word is off by default. When enabled, room audio is transcribed locally and not stored.
- API keys are read from the environment or `.env` only. `.env` is git-ignored.

## Optional WASI plugin worker

Plugin execution is disabled by default and requires `ULTRON_PLUGINS_ENABLED=true`, a valid WASI module, a manifest/module fingerprint-matched `compute` grant, and fresh approval for every run. Plugins execute in disposable child processes with Python isolated mode, no WASI preopened directories, no network capability, bounded memory/fuel/input/output, and a wall-clock timeout. Only stateless compute is supported; other manifest permissions do not expose host resources.

This is not yet a separate OS account, Windows AppContainer, Linux container, or kernel boundary. Treat third-party WASM modules as untrusted and do not enable them on sensitive machines until stronger OS-level isolation and independent sandbox-escape testing are added.

## Optional desktop control

Desktop input is disabled by default and requires `ULTRON_DESKTOP_CONTROL_ENABLED=true`. Each click, typing action, shortcut, and scroll requires fresh approval bound to its exact arguments and a recent screenshot fingerprint. ULTRON rejects stale observations, validates screen/input dimensions, captures a post-action frame, and never automatically retries or undoes an uncertain action. Recovery is observe-only.

Desktop screenshot analysis is local by default; cloud vision requires the separate `ULTRON_DESKTOP_ALLOW_CLOUD_VISION=true` opt-in. Password, OTP, and payment fields are blocked by the declared focus description, but this is not a substitute for OS accessibility-based field inspection. Do not use desktop automation for credential entry, payments, banking, or other high-impact workflows.

## Operator responsibilities

- Keep `ULTRON_PORT_ALLOWLIST` current so the sentinel does not flood you with expected ports.
- Run `ULTRON_DATA_DIR` on an encrypted disk: memories and conversation history are stored there in plain SQLite.
- Do not place real credentials in memories. Anything you say to ULTRON can be stored.

## Optional holographic web dashboard

The dashboard is disabled by default and binds to loopback. LAN binding requires the separate `ULTRON_HOLO_WEB_ALLOW_LAN=true` opt-in. Telemetry and control requests require the per-run pairing token; pairing details are returned only to loopback clients. Remote actions are allow-listed to voice stop and microphone mute. The dashboard uses HTTP, so expose it only on a trusted private network; do not port-forward it or expose it to the public internet. Remote emergency stop does not cancel an already-running build mission.
