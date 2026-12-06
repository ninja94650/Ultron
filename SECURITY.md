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

## Operator responsibilities

- Keep `ULTRON_PORT_ALLOWLIST` current so the sentinel does not flood you with expected ports.
- Run `ULTRON_DATA_DIR` on an encrypted disk: memories and conversation history are stored there in plain SQLite.
- Do not place real credentials in memories. Anything you say to ULTRON can be stored.
