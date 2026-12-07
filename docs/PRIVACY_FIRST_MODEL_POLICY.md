# ULTRON Privacy-First Model and Data Policy

## User promise

ULTRON's default mode is **strict local**: model inference, voice processing, vision, embeddings, memory, mission history and automation run on the user's computer. ULTRON does not send prompts, files, screenshots, microphone audio, memories or logs to a remote AI provider in this mode.

This is a design target for the next release. Existing branches currently contain cloud-provider configuration and must be updated and tested before this promise is advertised as implemented.

## Cost policy

- No paid inference APIs, subscriptions, API credits or mandatory hosted services.
- Local model inference has no per-token/API fee. The user still pays for hardware, electricity, storage and initial downloads.
- Model weights, runtimes and dependencies must be checked for exact license terms; free download does not mean unrestricted use.
- Cloud free tiers are not considered an acceptable default: quotas can change, content may be retained or used under provider terms, and free usage can require sending private data off-device.
- If local hardware cannot run a chosen model, ULTRON should offer a smaller local model or deterministic reduced-capability mode—not silently use cloud.

## Strict-local enforcement

A single policy gate must be consulted by every network-capable model and data path, not only the main chat router.

Strict-local must block:
- Cloud chat and reasoning providers.
- Cloud vision and screenshot uploads.
- Cloud speech-to-text, text-to-speech and real-time audio streams.
- Remote embeddings, rerankers and vector databases.
- Automatic provider failover.
- Telemetry, analytics, crash uploads and remote diagnostics.
- Unapproved remote browser, plugin and companion actions.

Allow explicit user-initiated operations such as downloading a model or updating the application. Display destination and purpose before transfer. Once downloaded, model execution should work offline.

## Data classification

| Class | Examples | Default handling |
|---|---|---|
| Public | Public webpages, public documentation | Local processing; external content remains untrusted |
| Personal | Preferences, reminders, user facts | Local storage with OS protections; user review/delete |
| Project | Source code, documents, build logs | Project-scoped local storage; never sent to cloud by default |
| Sensitive | Screenshots, microphone audio, private documents | Ephemeral processing unless explicitly saved; local only |
| Secret | Passwords, API keys, tokens, private keys, OTPs | Never include in model context or persistent memory; redact from logs |

## Storage and retention requirements

- Store data under the configured ULTRON data directory with restrictive OS file permissions.
- Use OS-backed key protection for encryption keys where practical (Windows DPAPI; platform keychain equivalents). Do not invent a home-grown cryptographic scheme.
- Evaluate SQLCipher or an equivalent maintained encrypted SQLite option before claiming database-at-rest encryption.
- Keep raw audio and screenshots ephemeral by default; saving them requires an explicit action.
- Provide memory inspection, export, correction and deletion.
- Provide mission-history retention controls and a clear purge operation.
- Redact credentials and sensitive values from logs, error reports and crash traces.
- Backups must be encrypted and deletable; document whether deletion propagates to backups.
- Do not claim data is encrypted at rest until implementation and tests prove it.

## Model supply chain

For each local model record:
- Publisher and exact model identifier/revision.
- License URL and reviewed license summary.
- SHA-256 or publisher-provided integrity metadata.
- Download origin and date.
- Required runtime and minimum hardware.
- Known limitations and intended capabilities.

Reject unknown or changed artifacts until re-reviewed. Model outputs are untrusted and cannot modify policy, permissions or system configuration.

## UI and consent

- Visible microphone/camera/screen-capture indicators.
- Separate controls for microphone, camera, screen capture, network access and remote provider access.
- Privacy shutdown stops capture and prevents queued media from being uploaded.
- Show a clear local/remote indicator beside every model session.
- Remote mode, if introduced, requires per-session disclosure of provider, model, data categories, retention caveat and destination.
- No hidden telemetry or silent cloud fallback.

## Privacy test gates

1. Unit tests for the central policy gate across chat, vision, speech, embeddings, tools and fallback.
2. Integration tests with mock HTTP servers asserting no external calls in strict-local mode.
3. Network-egress test on CI or a controlled test host for all privacy-sensitive processes.
4. Secret-redaction tests for logs, exceptions, mission artifacts and diagnostics.
5. Retention/deletion tests covering primary records, embeddings, indexes and backups.
6. Offline smoke test after dependencies and models have been installed.
7. A documented data-flow inventory reviewed for every new integration.

## Incident response

If data is sent to a remote provider unexpectedly:
1. Stop network-capable model sessions and disable integrations.
2. Preserve local logs with secrets redacted.
3. Identify affected data categories, provider, request path and time window.
4. Inform the user with known facts and uncertainties.
5. Add a regression test before re-enabling the affected path.

## Current implementation status

The current codebase has local Ollama support and local SQLite memory, but its example environment currently defaults chat to a cloud provider and documents free cloud tiers. Therefore this document describes the required policy, not a claim that the current branch already enforces it. The first implementation task is to make strict-local the default and add end-to-end no-egress tests.
