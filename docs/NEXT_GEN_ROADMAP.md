# ULTRON Next-Generation Roadmap

**Goal:** Make ULTRON a proactive, privacy-first desktop agent that understands context, manages long-running missions, operates applications safely, verifies real outcomes, and improves from user-approved feedback.

This extends the existing model router, resource manager, task scheduler, multi-agent orchestrator, SQLite memory, Sentinel, browser controller, WASI plugin worker, screenshot-bound desktop actions and holographic HUD. It does not replace them.

## Non-negotiable product constraints

1. **₹0 recurring model/API spend.** The default stack uses locally executed open-weight models and local tools. No paid API, credits, subscription model or mandatory hosted backend.
2. **Local-first privacy.** Prompts, files, screen captures, audio, memories, embeddings, mission logs and diagnostics stay on-device by default. No telemetry or cloud fallback.
3. **Cloud is not a privacy shortcut.** Free cloud tiers are not assumed private and are not part of strict-local mode. Any future remote provider must be disabled by default, disclose exactly what leaves the device and require per-session consent.
4. **Graceful offline operation.** After model/runtime downloads, core assistant, memory, planning, local vision, local speech and desktop control should work without internet.
5. **Security before autonomy.** Guardian Core remains independent of LLM decisions. No model, plugin, skill, webpage or sub-agent can grant permissions, bypass approvals or disable safety controls.
6. **No false completion.** A mission is complete only after independent verification of its requested outcome.

## Current baseline and gaps

The current development branch already includes adaptive local/cloud model routing, Ollama integration, SQLite memory with local embeddings, reminders, task scheduling, multi-agent mission orchestration, Sentinel, browser automation, a paired holographic dashboard, WASI plugin execution and screenshot-bound desktop actions.

Known gaps:
- The example environment currently selects cloud chat by default. This conflicts with the requested privacy-first default.
- The WASI worker has process/resource isolation but not a separate Windows AppContainer/restricted identity or Linux UID/user namespace.
- Desktop control is screenshot/coordinate based and has a screenshot-to-input race. Windows UI Automation should be added as a stable targeting layer.
- Persistent memory needs provenance, retention, export/delete controls and reviewable consolidation.
- Proactive monitoring and durable mission supervision are not yet complete.

## Architecture and module boundaries

| Capability | Proposed modules | Integration |
|---|---|---|
| Privacy policy and consent | core/privacy_policy.py, core/consent.py | Guardian Core, config, tool registry |
| Event bus | core/event_bus.py | Sentinel, scheduler, reminders, mission store |
| Proactive intelligence | core/proactive_engine.py, core/proactive_rules.py | Event bus; opt-in watchers; suggestions only |
| Memory provenance | memory/provenance.py, memory/retention.py | Existing UltronMemoryStore |
| Knowledge graph | memory/knowledge_graph.py | SQLite first; no hosted vector database |
| Dream/consolidation cycle | memory/consolidator.py | Idle-time summarization, deduplication, conflict detection |
| Durable missions | core/mission_store.py, core/mission_supervisor.py | Existing scheduler and orchestrator |
| Mission evidence | core/mission_evidence.py | Tool outputs, hashes, test reports, UI observations |
| Windows UIA | tools/windows_uia.py | Existing desktop control; optional pywinauto/comtypes |
| Computer-use policy | tools/computer_use_policy.py | Guardian approval and action-bound observations |
| Skill learning | tools/skill_recorder.py, tools/skill_evaluator.py | Existing skills manager; WASI for untrusted code |
| Local model catalog | core/local_model_catalog.py | Ollama; license and resource checks |
| Diagnostics | core/health_report.py | Sentinel and resource manager; local-only output |

These are proposed boundaries, not claims that the files already exist. Keep modules small and add tests before wiring them into the UI.

## Delivery phases

### P0 — Privacy-first defaults and model inventory

**Outcome:** A fresh installation uses local inference and does not silently transmit user data.

Implementation:
- Set example/default configuration to ASSISTANT_PROVIDER=ollama, VISION_PROVIDER=ollama, TTS_PROVIDER=local and ULTRON_ALLOW_PROVIDER_FAILOVER=false.
- Add ULTRON_PRIVACY_MODE=strict_local. In this mode reject cloud providers even if API keys exist; reject remote vision, cloud speech, cloud embeddings, hosted telemetry and remote fallback.
- Make local Ollama availability visible in diagnostics. If a model is unavailable, explain how to download it; never silently switch to a remote provider.
- Add a local model catalog with model ID, source, exact license, checksum, disk size, estimated RAM/VRAM, supported tasks and last verification date.
- Prefer local models whose licenses fit the user's intended use. Downloadable weights are not automatically open source or unrestricted.
- Support smaller quantized models and deterministic reduced-capability mode for machines without a GPU.

Candidate local stack (verify exact model revision, license and hardware before recommending/downloading):
- Chat/reasoning/coding: suitable Qwen-family instruct/coder model through Ollama.
- Vision: local vision-language model through Ollama.
- Embeddings: nomic-embed-text locally.
- Speech-to-text: local Whisper/faster-whisper.
- Text-to-speech: local Piper or another local voice.
- Wake word/VAD: local lightweight detection.
- OCR: local Tesseract or PaddleOCR.

Acceptance tests:
- With strict_local enabled, mock cloud endpoints and assert zero outbound requests from chat, vision, speech, embeddings and fallback paths.
- A configured cloud key cannot override strict_local.
- Provider outage returns a local/offline explanation, not a context upload.
- Test clean configuration and migration from existing .env files.
- Document that local inference has no per-request API fee but still uses hardware, electricity, storage and initial download bandwidth.

### P1 — Event-driven proactive intelligence

**Outcome:** ULTRON notices useful events but never performs consequential actions without authorization.

Implementation:
- Introduce a typed local event bus for reminders, mission state, Sentinel alerts, watched project files, CI results and user-approved calendar sources.
- Add configurable watchers with explicit scope, polling limits, pause/resume, quiet hours and notification budgets.
- Proactive engine creates suggestions and drafts only. It cannot click, send, delete, install, purchase, commit or modify files without a separately approved mission.
- Add duplicate suppression, cooldowns, confidence thresholds and a "why am I seeing this?" explanation.
- Store watcher configuration locally and expose all watchers in the HUD.

Acceptance tests:
- No watcher starts unless enabled by the user.
- Quiet hours and pause controls are enforced.
- Duplicate events do not create notification storms.
- Prompt injection in watched content is treated as untrusted data.
- Event bus restart/recovery does not lose or duplicate critical events.

### P2 — Living memory and dream cycle

**Outcome:** Memory becomes reviewable, attributable and controllable rather than an opaque transcript dump.

Implementation:
- Add provenance to every memory: source type/ID, timestamp, confidence, project scope, retention class and user-confirmed status.
- Separate user facts, project facts, preferences, procedures and temporary task context.
- Add an entity/relation graph backed by SQLite; keep embeddings local and optional.
- Run consolidation only when idle and only on local models. Consolidation proposes merges/updates; it never silently overwrites user-confirmed facts.
- Detect contradictions and show both source records.
- Add inspect, correct, export, delete, retention and "do not remember this" controls.
- Exclude secrets, credentials, private keys, payment data and sensitive screen/audio content from memory by default.

Acceptance tests:
- Every generated memory has traceable provenance.
- Consolidation is deterministic where possible and reviewable otherwise.
- User-confirmed facts cannot be silently overwritten.
- Deletion removes records and derived embeddings/index entries.
- Export/import round-trips without duplicates.
- Retrieval is scoped by project and permission.

### P3 — Durable Mission Control

**Outcome:** Long-running tasks survive application restarts and produce auditable deliverables.

Implementation:
- Persist mission plan, dependencies, status, owner agent, deadlines, checkpoints, approvals, retries and artifact hashes.
- Add a supervisor that resumes only safe idempotent steps after restart.
- Show mission timeline, current step, blockers, resource usage, approvals, verification evidence and cancellation.
- Require explicit approval for external side effects and destructive changes.
- Create a delivery manifest with output paths, hashes, tests run/results, known limitations and rollback instructions.
- Propagate cancellation to child agents and tools.

Acceptance tests:
- Restart during every mission stage and verify safe resume.
- Cancellation stops child work and prevents later steps.
- Duplicate task delivery does not duplicate side effects.
- Mission cannot report success when required tests or artifact checks fail.
- Approval is bound to exact action, target and parameters.

### P4 — Reliable computer use

**Outcome:** ULTRON targets application controls by identity where possible, not only screen coordinates.

Implementation:
- Add Windows UI Automation as the first platform adapter; use stable automation IDs, control types, labels, window identity and bounding rectangles.
- Keep screenshot vision as fallback and cross-check. UI text is untrusted data, never authority.
- Bind every action to a fresh observation, app/window identity, target element fingerprint and exact approval.
- Verify postconditions through UIA state plus screenshot evidence.
- Add stale-element detection, focus checks, timeout handling and recovery by re-observation.
- Keep credentials, OTPs, payment forms, security settings and destructive operations blocked or separately gated.
- Add Linux/macOS adapters later behind the same interface.

Candidate dependencies:
- Windows: pywinauto/comtypes as optional extras; evaluate accessibility coverage and package provenance.
- Browser: retain existing Playwright isolation and approval layer.
- Desktop: retain PyAutoGUI only as a constrained fallback.

Acceptance tests:
- UIA adapter is unavailable gracefully on non-Windows.
- Stale or ambiguous element references fail closed.
- Focus changes between observe and act reject the action.
- UIA and screenshot postconditions agree for supported controls.
- No action is repeated automatically after uncertain execution.

### P5 — Skill learning and self-diagnostics

**Outcome:** ULTRON learns repeatable procedures without silently changing its trust boundary.

Implementation:
- Record user-approved workflows as declarative steps with preconditions, expected postconditions and rollback guidance.
- Replay in dry-run mode first; require approval before mutations.
- Evaluate skills against fixtures and sandboxed test workspaces.
- Route executable third-party code only through the isolated WASI worker; never import Python plugins.
- Add local health reports for model availability, disk/RAM pressure, database integrity, worker sandbox status, media indicators and failed integrations.
- Self-repair may propose a patch and create a backup; apply only after approval and test success.

Acceptance tests:
- Generated skills are never auto-enabled.
- Skill replay halts on precondition mismatch.
- Third-party plugin code cannot access host files/network.
- Self-repair cannot edit Guardian Core policy or grant itself permissions.
- Diagnostics redact secrets and stay local.

### P6 — Optional companion ecosystem

**Outcome:** Secure remote presence without making a cloud backend mandatory.

Implementation:
- First build a local-network companion using mutually authenticated pairing, short-lived device keys and end-to-end encrypted messages.
- Use direct connections where possible; relays are optional and must not receive plaintext.
- Show connected devices and allow local revocation.
- Keep phone camera/microphone access off until explicitly invoked.
- Smart-home integration uses local Home Assistant APIs and per-device allowlists.

Acceptance tests:
- Unpaired devices cannot read/control ULTRON.
- Revocation invalidates existing sessions.
- LAN mode binds only to an explicitly selected interface.
- Remote actions use the same Guardian policy and approval system.
- No cloud account is required for core desktop use.

## Dependency policy

- Core: Python standard library wherever practical.
- Local inference: optional Ollama integration; model weights from trusted publishers.
- Database: SQLite; no hosted database requirement.
- Speech: existing local Whisper path; optional local TTS engine.
- Desktop: PyAutoGUI optional; Windows UIA adapter optional.
- Browser: existing Playwright optional extra.
- Plugins: existing Wasmtime optional extra.
- No paid APIs, mandatory hosted databases, analytics SDKs, hosted vector stores or subscription services.

Pin dependencies, review licenses, scan packages, produce an SBOM and keep optional capabilities isolated. Free-to-download does not mean unrestricted use.

## Priority order

1. P0 strict-local model/privacy enforcement.
2. P3 durable Mission Control, reusing scheduler/orchestrator.
3. P1 proactive engine, read-only suggestions first.
4. P2 provenance-aware memory and reviewable consolidation.
5. P4 Windows UIA.
6. P5 skill learning and diagnostics.
7. P6 companion ecosystem.

P0 is a release gate: do not ship proactive watchers or companion connectivity until strict-local mode and privacy tests pass.

## Definition of done

- Tests cover normal, failure, restart, cancellation and adversarial input paths.
- Privacy tests prove what stays local and that no hidden network fallback occurs.
- Guardian Core authorizes every mutation independently of model output.
- Documentation lists data accessed/stored, network destinations, permissions and deletion behavior.
- CI passes on supported Python versions and Windows-specific tests run on Windows.
- No merge or production release until the user reviews the PR.
