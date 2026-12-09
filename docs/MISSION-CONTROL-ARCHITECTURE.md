# ULTRON Mission Control Architecture — Foundation

**Status:** Foundation primitives staged; integration remains in progress. Private Windows desktop only. No public deployment or release is authorized.

## Product structure

Mission Control owns mission state, policy, approvals, cancellation, event history and recovery. Workspaces are first-class views over one runtime:
- **Developer Studio (primary):** project explorer, editor, multi-file plan, diff review, diagnostics, tests, Git and sandboxed task terminal.
- Voice Assistant: voice input/output and queued requests; cloud transmission consent is separate from microphone activation.
- Tools & Connectors: registered capabilities with explicit scopes.
- Knowledge & Memory: user-controlled inspection and retention.
- Screen Vision: on-demand capture; cloud transmission requires explicit consent.
- Activity & Security: approvals, denials, outcomes, STOP events and audit history.

Developer Studio is a full project workspace, not a chat wrapper. All agent operations pass through the shared execution pipeline.

## Trusted pipeline

Workspace UI -> deterministic router -> mission graph -> trusted tool registry -> policy engine -> approval gate -> isolated adapter -> verification -> audit/checkpoint.

The renderer is untrusted. It cannot assign risk tiers, mint approvals or invoke tools directly. Model output may propose a tool and arguments; application-owned registry metadata defines permissions.

## Permission contract

| Tier | Meaning | Assist | Safe |
|---|---|---|---|
| 0 | Read-only | Allow if scoped | Allow if scoped |
| 1 | Reversible, sandboxed | Allow in approved workspace | Ask |
| 2 | Sensitive: shell, installs, edit/delete, messages | Always ask | Always ask |
| 3 | Critical: credentials, system settings, irreversible | Typed confirmation | Typed confirmation |

Unknown tools are denied. Screen/mic/camera/A/V data sent to cloud needs explicit consent even for Tier 0. Spend-capable actions and paid fallback are prohibited; ULTRON_MAX_SPEND=0 is a hard invariant. Approvals are one-shot, short-lived and bound to exact tool plus arguments. MCP and runtime skills must be reviewed and registered. UI mode is a request, never the authorization boundary.

## STOP, recovery and isolation

Escape/tray STOP cancels the graph, subprocess groups, browser contexts and pending work; adapters must implement process-tree termination and safe points. STOP must not merely hide the UI. SQLite checkpoints store mission status/node/state; resume re-evaluates policy and requires fresh approvals.

Developer commands must run in disposable, resource-limited workspace sandboxes with explicit read/write roots and network disabled by default. Browser automation uses ephemeral contexts, never persistent profiles. Desktop control is allowlisted, not unrestricted PyAutoGUI. File/Git operations are workspace-scoped and show diffs before sensitive writes. Secrets stay in Windows Credential Manager/OS keyring and are excluded from prompts and logs.

## Current implementation

The new core/mission_control package provides standard-library foundations for trusted tool metadata, risk decisions, external-transmission consent, action-digest approvals, critical typed confirmation, SQLite audit history, cooperative STOP callbacks and SQLite checkpoints.

The assistant integration now routes model-proposed tools through the backend policy engine, uses one-shot audited approvals for registered reversible/sensitive actions, gates memory deletion, ignores the legacy auto-confirm flag, and blocks screen/clipboard transmission unless a per-action consent callback is explicitly provided. The default mode is Safe. Unresolved approvals remain pending; denials and expired prompts are audited.

**Deliberately disabled:** the legacy mission graph is blocked both at the assistant registry and at the desktop callback. Its generated-file writes and test subprocess execution are not yet isolated. Screen analysis is also blocked at the desktop callback until a per-capture cloud-consent UI exists.

This is a partial integration, not full mediation. Direct legacy intent handlers and some UI callbacks still need systematic coverage. Electron IPC, FastAPI/WebSocket mission streaming, durable graph resume and Developer Studio's real project adapters are not yet wired. Do not expose shell, arbitrary file mutation, browser or desktop-control tools through the prototype UI.

## Next sequence

1. Integrate the gate into every Python dispatch path; remove legacy auto-confirm bypasses.
2. Add mission events, deterministic routing, LangGraph interrupt/resume and checkpoint persistence.
3. Connect Electron through narrow validated preload APIs; keep renderer network access disabled.
4. Build Developer Studio project scanning, editor buffers, diff review, tests and Git on scoped adapters.
5. Add isolated code execution, browser automation and controlled desktop operations.
6. Add MCP and reviewed skill installation, voice queue and crash recovery.
7. Test approval replay/tampering, workspace escape, cancellation races, worker termination and resume reauthorization.

Run python -m unittest discover -s tests -p test_mission_control.py -v. The new package uses only Python standard library; full app tests and Windows packaging remain required before a release candidate.
