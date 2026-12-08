# Security policy

ULTRON can open applications, read the clipboard, capture the screen, and start build
missions. Treat it as privileged software.

## Reporting a vulnerability

Do not open a public issue. Report privately to the maintainer with steps to reproduce,
affected version, and impact. Expect an acknowledgement within 5 working days.

## Built-in safeguards

- Application launching uses a fixed allow-list. Speech and model output never become shell strings.
- Only `http` and `https` URLs are opened.
- Mission launches, app/URL/file opens, file changes, and memory deletion require one-shot approval.
- The optional hologram server only binds to an IPv4 loopback address; API calls require a per-run
  token and same-origin request, and telemetry is reduced to bounded fields before rendering.
- The optional Remote PWA server (`triggers/remote_pwa.py`) enforces HTTPS/TLS for non-loopback
  access, pairs phones via short-lived, single-use, rate-limited pairing codes, stores only SHA-256
  hashes of per-device bearer tokens, sets `Permissions-Policy` to block microphone/camera/screen
  capture in the browser, and provides one-tap Disconnect and device revocation.
- `VISION_PROVIDER=ollama` keeps screenshots on the local machine.
- The wake word is off by default. When enabled, room audio is transcribed locally and not stored.
- API keys can be loaded from environment variables or `~/.ultron.env`. The project `.env` is
  git-ignored, but ignored files can still be synced by OneDrive or another cloud drive.
- By default, databases and generated runtime state live in `~/.ultron/data`, outside the repo.
- When an online model is configured, chat messages and selected saved context are sent to that
  provider. A host firewall cannot prevent data from being sent by an application you allowed to
  make outbound HTTPS requests; review the provider and its data policy.

## Operator responsibilities

- Keep `ULTRON_PORT_ALLOWLIST` current so the sentinel does not flood you with expected ports.
- Keep `~/.ultron` on an encrypted disk: memories and conversation history are stored in plain SQLite.
- Do not place real credentials in memories. Anything you say to ULTRON can be stored.
