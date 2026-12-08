# ULTRON Mission Control — Architecture Milestone

**Status:** Foundation implementation in progress  
**Scope:** Local Windows desktop app; no public deployment  
**Primary workspace:** Developer Studio  
**Default operating mode:** Safe  
**Application spend ceiling:** ₹0 / USD 0.00

## 1. Product decision

Mission Control is the shared execution shell for ULTRON. It owns the active operating mode, Guardian policy, approval queue, audit history, agent event stream, and global STOP. Developer Studio remains a primary workspace within this shell and uses the same policy gateway as every other capability.

Workspaces are views over shared services, not independent agents with separate permissions:

- Developer Studio — project exploration, planning, code changes, tests, Git and review
- Voice Assistant — local speech input/output and explicitly consented cloud transmission
- Browser and Desktop — isolated browser automation and scoped desktop actions
- Tools & Connectors — registry, MCP discovery and capability permissions
- Knowledge & Memory — local memory and user-controlled retention
- Security Center — approvals, policy, audit and privacy controls

## 2. Execution architecture

    Electron Mission Control
      ├─ Developer Studio (primary workspace)
      ├─ Mission graph / agent status
      ├─ Guardian mode selector + approvals
      ├─ Global STOP (Esc + tray)
      └─ Authenticated preload bridge
            |
            | loopback HTTP + WebSocket, ephemeral session token
            v
    FastAPI Mission Control API (127.0.0.1 only)
      ├─ Operating mode + consent grants
      ├─ Tool registry API
      ├─ Approval and audit API
      ├─ WebSocket event stream
      └─ Global STOP endpoint
            |
            v
    LangGraph execution runtime
      ├─ Tool manifest lookup
      ├─ Risk policy evaluation
      ├─ interrupt() before approval-required actions
      ├─ User approval / typed confirmation
      ├─ Tool handler with cooperative stop checkpoints
      └─ SQLite durable graph checkpoint
            |
            v
    Guardian policy + append-only audit log + registered tools

The model may propose an action, but it cannot set the risk tier, approve itself, change the operating mode, or bypass the registry. The backend resolves a tool's registered policy and enforces it immediately before execution.

## 3. Permission policy

| Tier | Meaning | Assist mode | Safe mode |
|---|---|---|---|
| 0 | Read-only | Automatic | Automatic |
| 1 | Reversible, sandbox-bounded | Automatic only when declared reversible | Ask |
| 2 | Sensitive | Always ask | Always ask |
| 3 | Critical / irreversible | Fresh typed confirmation | Fresh typed confirmation |

Additional hard rules:

- A tool not registered with a policy is rejected.
- Shell, installs, arbitrary desktop control, file deletion and external messages must be Tier 2 or higher.
- Credentials, operating-system settings and irreversible operations must be Tier 3.
- Any paid action is blocked. Tier 3 approval cannot override the ₹0 budget. Model routing accepts only OpenRouter's free-only router or exact provider:model entries in the free-model allowlist.
- Provider failover is disabled by default. When the primary free provider is rate-limited or unavailable, ULTRON stops rather than rotating to another account/provider.
- Screen, microphone, camera, audio and other declared external-data capabilities require an explicit, tool- and argument-bound, single-use consent grant. A tool manifest must declare the exact capability; read-only classification does not waive privacy consent.
- Dynamic skills and MCP tools are untrusted until registered with an explicit risk policy. Skill creation/editing is Tier 2.
- Tier 3 confirmation is action-bound: the UI receives a fresh phrase containing the action ID suffix. Approval is not reusable for another action.
- Mode changes are recorded in the audit log. Safe is the default.

## 4. Guardian and execution contracts

Every capability must provide a stable tool_id, human-readable description, risk tier, reversibility declaration and an executor. The executor receives an ExecutionContext; it must call context.checkpoint() before each externally visible or destructive side effect.

LangGraph pauses using interrupt() for Tier 1 (when required by mode), Tier 2 and Tier 3 actions. Approval resumes the same checkpointed graph thread. Denial does not execute the handler.

The renderer is not a security boundary. In the Mission Control API execution path, approval is enforced in the Python service, and Electron exposes only a narrow preload API. The API binds to loopback, requires a random per-launch token, rejects non-local origins, disables API documentation routes, and does not expose a general shell endpoint.

## 5. Global STOP semantics

- Escape in Mission Control sends the STOP request unless an approval/modal dialog is open.
- The system tray exposes GLOBAL STOP — cancel active work.
- STOP signals cooperative cancellation events for running tool handlers and invalidates pending approvals.
- Tools must check their stop token before each side effect. A long-running third-party operation that does not support cancellation may not stop immediately; its adapter must document this limitation.
- STOP does not silently roll back already completed external side effects. It records a durable audit event and prevents pending approvals from being resumed.

## 6. Persistence and audit

- LangGraph checkpoints are stored in a local SQLite database under ULTRON's data directory.
- Guardian decisions and approvals are written to an append-only SQLite audit table.
- Each audit record contains the previous event hash and its own SHA-256 hash, making edits detectable during chain verification. This is tamper-evident, not a substitute for a signed remote audit service.
- Pending approval requests are reconstructed from the audit trail and graph checkpoints after a restart.
- Secrets and sensitive argument values are redacted from approval/audit payloads.
- Provider credentials can be stored in Windows Credential Manager through the OS keyring adapter; environment variables are development/CI overrides only.

## 7. Local API

The Electron process starts the engine in Mission Control API mode with:
- Host: 127.0.0.1
- Port: ephemeral per launch, reserved on loopback by Electron
- Per-launch random ULTRON_MISSION_TOKEN
- HTTP authentication header: X-ULTRON-Token
- WebSocket event endpoint: /ws/events

Routes:
- GET /health
- GET /api/state
- PUT /api/mode
- GET /api/tools
- POST /api/consent
- POST /api/actions
- GET /api/approvals
- POST /api/approvals/{action_id}
- POST /api/stop
- GET /api/audit
- WS /ws/events

Only loopback binding is accepted. Do not expose this API through a router, tunnel, reverse proxy or public deployment. The phone companion must use a separately designed authenticated pairing channel.

## 8. Milestone delivery map

### Foundation delivered in this branch
- Central Guardian risk-tier policy and Assist/Safe modes
- Policy-bound tool registry
- LangGraph interrupt/resume runtime with SQLite checkpointing
- Local append-only audit log with chain verification
- Authenticated loopback FastAPI and WebSocket service
- Mission Control mode selector, approval queue and live event panel
- Escape and system-tray Global STOP
- Developer Studio retained as the primary engineering workspace
- Focused unit tests for tier decisions, consent, spend blocking, approvals, checkpoints and STOP

### Next integration milestones
1. Add a deterministic command router for known local commands before any model call; no eligible free model means stop or return a deterministic result.
2. Migrate legacy assistant/tool calls into the shared registry and Guardian gate; remove parallel direct execution paths.
3. Register read-only project/file/Git tools and connect real project selection to Developer Studio.
4. Add sandboxed write tools, diff previews, backups and explicit per-operation approvals.
5. Add browser automation in an isolated Playwright context; do not reuse persistent browser profiles.
6. Add closed-loop desktop automation (observe → act → verify → recover) behind scoped window/process capabilities and Guardian approval.
7. Add MCP discovery with manifest validation, per-tool permissions and OS-isolated workers.
8. Add dynamic skill authoring with Tier 2 approval and a review/signing workflow.
9. Add wake-word/speech queue and consent UI; keep cloud microphone/screen transmission opt-in.
10. Add crash/restart, STOP race, malicious tool manifest, origin/auth and Windows installer integration tests.

## 9. Current limitations — do not overstate readiness

- The registry currently exposes only system.status; other capabilities are not yet registered for execution.
- The older Python HUD / assistant orchestration path has not yet been migrated to this Guardian registry. The packaged Electron launcher starts the new API-only mode; do not treat the legacy direct-tool path as governed by the new Mission Control policy until its migration is complete.
- The legacy mission runner no longer launches generated tests with host subprocesses. Test execution remains disabled until a disposable, network-restricted runner is connected.
- Developer Studio UI is present, but its sample project tree/editor is still preview data. Real project access, code editing, Git operations, terminals and test execution are not connected to the new API yet.
- The agent graph is a Mission Control visualization; the Scout → Architect → Developer → Security → Test multi-agent mission pipeline is not yet wired into this API runtime.
- Voice confirmation is not implemented. Tier 3 currently requires typed confirmation.
- Legacy screen inspection now requires a separate confirmation dialog before capture and cloud transmission. Gemini Live requires the explicit consent dialog plus an exact free-live-model allowlist entry.
- Playwright, PyAutoGUI, MCP and runtime skill creation are not enabled by this milestone.
- STOP is cooperative at tool boundaries; it cannot guarantee interruption of an uninterruptible OS or network call.
- The local API and UI require Windows packaging and clean-install verification before a release can be considered ready.

## 10. Non-negotiable operating constraints

- Cloud model inference only; no Ollama or local LLM fallback.
- No paid APIs, credits, paid fallbacks or hidden spend. ULTRON hard-blocks positive estimated tool cost.
- No public deployment, no unauthenticated remote listener and no automatic remote phone access.
- No unrestricted shell, arbitrary filesystem access or ambient screen/microphone capture.
- No merge, production deployment, release tag or public release without explicit user approval.
