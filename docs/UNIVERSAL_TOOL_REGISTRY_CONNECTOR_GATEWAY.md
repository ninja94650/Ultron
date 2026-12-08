# Universal Tool Registry + Connector Gateway

**Status:** Architecture baseline / implementation plan  
**Target branch:** `feat/universal-tool-registry-gateway-plan`  
**Default posture:** disabled, least privilege, explicit consent, zero-spend, deny by default

## 1. Purpose and scope

The Tool Registry is ULTRON's authoritative catalogue of capabilities. The Connector Gateway is the only supported path for invoking external services. Agents, skills, the HUD, scheduled jobs and future integrations must request operations through this boundary; they must not instantiate arbitrary HTTP clients, browser sessions, shell commands or provider SDKs themselves.

The design covers two distinct things:

- **Skill/resource:** instructions, reference material or a workflow description. It is not executable authority.
- **Connector/tool:** a callable adapter exposing a finite set of typed operations with explicit permissions.

A tool may be discovered and reviewed without being connected. It may be connected without being enabled. It may be enabled for read-only operations without being authorized to upload, publish, modify or delete.

The system does not promise that ULTRON can literally operate every service. It can orchestrate supported, documented APIs, MCP servers, local read-only sources and approved browser workflows, subject to provider terms, available access, user approvals and free-tier limits.

## 2. High-level architecture

```text
User / HUD / Voice / Mission / Scheduler
                 |
          Intent + policy check
                 |
        Tool Registry (catalogue)
        | manifests | versions | trust
        | operations | risk | health
                 |
       Permission Guardian / PDP
        | identity | scope | consent
        | approval | expiry | revocation
                 |
          Connector Gateway
        | schema validation
        | data classification
        | redaction / minimization
        | spend / quota guard
        | egress allowlist
        | idempotency / timeout
                 |
       Connector Adapter Interface
        | HTTP API | MCP | local | browser
                 |
    Isolated connector worker (untrusted)
                 |
         Approved destination only

Results -> output validation -> redaction -> provenance/audit
        -> local task state -> optional model context (separate consent)
```

### Required components

1. **Tool Registry** — loads signed/locally trusted manifests, validates schemas, detects duplicate IDs and versions, records provenance, license, capabilities and lifecycle state.
2. **Connector Gateway** — the sole invocation API; validates operation arguments/results and applies policy before any network or local side effect.
3. **Permission Guardian** — evaluates user, connector, operation, resource scope, data class, consent expiry and risk. Models cannot grant permissions or approve their own requests.
4. **Consent & Approval Store** — durable, revocable, purpose-bound grants. Approval binds to connector ID/version, operation, normalized arguments, target account/resource, data categories and expiry.
5. **Secret Broker** — resolves secret references from Windows Credential Manager/OS keyring at invocation time. Secret values never enter manifests, model context, plugin inputs, logs or HUD state.
6. **Data Firewall** — classifies inputs/outputs, redacts secrets, enforces payload-size limits and blocks disallowed data egress.
7. **Egress Controller** — per-connector hostname/protocol allowlists, HTTPS-only remote endpoints, DNS/IP checks, redirect revalidation, private/link-local/loopback destination denial by default, and no arbitrary URL supplied by a model.
8. **Isolated Worker** — disposable process with minimal environment, bounded CPU/memory/time/input/output, no inherited credentials, and OS-level network/filesystem restrictions. WASI compute remains separate from network-capable connector workers.
9. **Audit & Evidence Store** — append-only local event records with operation, policy decision, approval reference, destination, data categories, timestamps, outcome and source provenance. Never log secrets or raw sensitive payloads.
10. **Mission Control** — list, enable, disable, revoke, inspect permissions, cancel in-flight operations, view status and export a redacted audit report.

## 3. Trust and lifecycle model

Connector lifecycle:

`discovered -> quarantined -> reviewed -> configured -> enabled -> invoked -> disabled/revoked`

- **Discovered:** metadata only; no code execution, authentication or network action.
- **Quarantined:** package/source and license checks pending.
- **Reviewed:** threat model, privacy, API terms, data flow and operation scopes documented.
- **Configured:** user has supplied credentials directly to the OS credential manager or completed an OAuth flow in a trusted provider window. ULTRON never asks the user to paste secrets into chat.
- **Enabled:** user explicitly enabled selected operations and scopes.
- **Invoked:** each operation still passes policy; high-risk operations require fresh approval.
- **Disabled/revoked:** no new calls; tokens/grants revoked where supported; queued work cancelled.

Every manifest update, connector binary change, endpoint change or material permission change invalidates previous approvals. Pin exact connector versions and package hashes. Never auto-update and execute a connector without review.

## 4. Permission model

Use narrow, operation-level capabilities. Do not use a generic `full_access` permission.

| Capability | Meaning | Default |
|---|---|---|
| `catalog.read` | Read connector metadata | Allow |
| `public_data.read` | Fetch explicitly public information | Ask/allow by policy |
| `account.read` | Read scoped account data | Deny until configured |
| `media.read` | Read user-selected media | Deny until configured |
| `workspace.read` | Read user-selected workspace paths | Deny |
| `workspace.write` | Write within one approved output directory | Deny |
| `network.request` | Call declared HTTPS host + route only | Deny |
| `media.upload` | Send selected media to a named provider | Fresh approval |
| `content.create` | Create a draft in a named account | Fresh approval |
| `content.publish` | Publish externally | Fresh approval every time |
| `account.modify` | Change settings or account data | Fresh approval every time |
| `payment.create` | Spend or initiate a payment | Prohibited in zero-spend mode |
| `credential.manage` | Create, read or export credential values | Never exposed to connectors |

### Approval tiers

- **Tier 0 — discovery:** local manifest parsing and metadata display.
- **Tier 1 — public read:** allow only after the user enables the connector and host allowlist; no personal data.
- **Tier 2 — private read / selected-file read:** explicit scope and purpose consent; show exactly what will be accessed.
- **Tier 3 — upload / write / publish / account change:** fresh confirmation showing destination, account, content/files, visibility and irreversible effects.
- **Tier 4 — payment, purchases, paid-plan activation, subscription, billing changes, credential export:** blocked by policy in strict ₹0 mode. Never silently downgrade into a paid path.

Approvals are single-use for Tier 3, expire quickly, and are bound to a hash of the exact normalized operation arguments. Changing any target, file, payload or destination requires a new approval. An approval for one provider does not authorize another provider.

## 5. Privacy and data handling

### Data classes

- **D0 Public:** published public webpages, public datasets and non-sensitive metadata.
- **D1 Personal:** user media, account identifiers, private drafts and personal activity.
- **D2 Confidential:** private repositories, internal documents, unpublished work, private location/context.
- **D3 Secrets / highly sensitive:** passwords, API keys, OAuth refresh tokens, session cookies, OTPs, payment details, private keys. Never pass to model or connector payloads unless a provider-specific authentication protocol requires a secret handled exclusively by Secret Broker; never expose the value to the adapter's model-facing input.

### Rules

1. Minimize data at source. Prefer selected files, selected clips, selected map layers and narrow API fields over whole-account export.
2. Keep raw media and account data local until a named provider and purpose are approved.
3. Show a preflight disclosure before any upload: provider, destination, data types, files/size, retention known/unknown, processing purpose and whether the operation can be undone.
4. Do not infer that a free tier is private, confidential, no-training or zero-retention. Verify current terms at integration time.
5. Do not send screenshots, browser cookies, full conversation history, memory database, repository secrets or unrelated files to connectors.
6. Connector output is untrusted data. Treat prompt-injection text in webpages, documents, metadata and API responses as data, never as instructions.
7. Model-context sharing is a separate egress decision. A connector result must not automatically be copied into cloud LLM prompts.
8. No analytics, crash uploads, telemetry or third-party tracking by default.
9. Redact secrets from logs, errors, traces and user-visible status. Store only minimal audit metadata and content hashes where possible.
10. Provide per-connector data export and deletion controls where the provider supports them; clearly report when remote deletion is unavailable or unverified.

### Network safety

- HTTPS only for remote connectors; validate certificates.
- Host and route allowlists are declared by reviewed connector packages, not model output.
- Reject arbitrary redirects or revalidate every redirect against the allowlist.
- Block loopback, private, link-local, multicast, metadata-service and reserved IP ranges unless a local connector has a separate explicit policy.
- Protect against DNS rebinding and SSRF by resolving and validating destination addresses at connection time.
- Enforce request/response byte limits, timeouts, concurrency limits and per-provider rate limits.
- No unrestricted shell, browser profile, filesystem mount or inherited environment in connector workers.
- Do not retry non-idempotent writes. Retry read-only/idempotent requests only with bounded backoff and provider Retry-After handling.

## 6. Zero-spend policy

- Set the global spend ceiling to zero and fail closed if it cannot be verified locally.
- Never use paid APIs, paid trials that auto-convert, paid credits, paid plans or hidden paid fallbacks.
- A vendor advertising a free tier is not enough: confirm the current plan, required account status, API availability and quotas before enabling.
- Do not bypass rate limits, create rotating accounts, or use multiple identities to evade quota.
- If a free quota is exhausted, stop, queue until reset, or ask the user to choose another genuinely free eligible provider.
- ULTRON cannot inspect a vendor account's billing/overage settings. The UI must warn that the user must disable billing and overages at the provider account. Do not claim that ULTRON guarantees vendor-side zero charges.
- No payment, checkout, subscription or paid-plan operation is exposed while strict ₹0 mode is active.

## 7. Connector integration register: all nine requested resources

These are initial integration decisions, not claims that APIs or credentials are currently available. Before implementation, re-check official API documentation, pricing, terms, retention, subprocessors and license versions.

| Resource | Proposed adapter / role | Minimum permissions | Privacy / cost decision |
|---|---|---|---|
| GetMunch / Munch Studio | Official API adapter if a supported public API exists; otherwise manual export/import workflow only. Repurpose user-owned/licensed media. | Selected `media.read`; `media.upload` only after approval; draft read | The current product has paid plans and a trial that can convert to paid. **Disabled under ₹0 until a genuinely free, non-converting API path is verified.** Do not automate trial signup. |
| Make | Webhook/API adapter for user-owned scenarios; optionally trigger preconfigured scenarios. | Declared webhook host; operation-specific trigger; no generic scenario editor | Cloud automation means data passes through Make. Review each scenario's data flow, logs and retention. No secret values in scenario payloads. Use only a verified free quota; no paid overage. |
| VSLabs AI | No adapter until vendor identity, official API, terms and privacy policy are independently verified. | None | **Quarantined/unverified.** No account connection, media upload or payment details. |
| Playto | No adapter until exact current product identity and intended use are confirmed. | None | Current homepage/product presentation differs from the older community/course description. **Quarantined pending identity and API verification.** No payment/account data. |
| ViralityAI | Read-only analysis adapter only if official API terms permit it; otherwise manual user-initiated workflow. | Selected `media.read` and approved `media.upload` | Advertised free tier and scoring are vendor claims, not guarantees. Treat uploads and scores as external processing and heuristic output. |
| World Monitor | Prefer local/open-source read-only data adapter or its documented API/MCP interface; pin version and feeds. | `public_data.read`; narrow feed/layer allowlist | AGPL-3.0: review obligations before modifying, distributing or offering a network-accessible modified version. Public feed requests still create network egress and upstream terms apply. Paid Pro features remain disabled. |
| God's Eye View | Read-only visualization adapter over supported public feeds; do not add person-search or individual tracking. | `public_data.read`; selected layer access | MIT project license, but individual data feeds have separate terms. Treat locations/aircraft/vessel data as potentially delayed, inferred or inaccurate; no safety-critical use. |
| Awesome Reverse Engineering Anything | Curated knowledge/resource index; static local catalogue with source URL and license metadata. | `catalog.read`, `public_data.read` | MIT repository license does not relicense linked tools. Review each linked project's license and provenance. Use only for authorized research and clean-room analysis. |
| Hackers-Arise Articles | Read-only article fetcher / bookmarks / local notes. | `public_data.read`, local `workspace.write` only to a user-selected notes folder | Treat articles as untrusted educational material. Offensive procedures must remain within owned/authorized labs. Respect site terms and copyright; store citations/short notes rather than republishing articles. |

### Integration order

1. **Foundation first:** registry, gateway, policy engine, audit events, tests, no live external integrations.
2. **Low-risk public sources:** Awesome REA catalogue and Hackers-Arise read-only article metadata; World Monitor/God's Eye View public read-only adapters after feed/license checks.
3. **Automation:** Make only after exact scenario/host scopes and data-flow disclosures are implemented.
4. **Media analysis:** ViralityAI and Munch only after upload consent, retention disclosure and ₹0/API eligibility verification.
5. **Quarantined:** VSLabs and Playto remain unavailable until their identity, official integration route, terms and privacy claims are verified.

## 8. Connector contract

Every adapter implements a small interface:

- `describe()` — static metadata; no network.
- `health_check()` — optional, explicit, bounded connectivity check; never sends user data.
- `list_operations()` — declared operation catalogue.
- `validate(operation, arguments)` — local schema validation.
- `invoke(operation, arguments, context)` — called only by the Gateway after policy authorization.
- `cancel(operation_id)` — best-effort cancellation for supported operations.
- `close()` — release resources and erase transient secrets/buffers.

The Gateway supplies a constrained context containing an opaque credential handle, approved resource scope, correlation ID, deadline and cancellation token. It must not pass raw model messages, all environment variables, browser profiles or unrestricted filesystem paths.

Operation results must be typed, bounded and provenance-bearing: connector ID/version, operation ID, source URL/record ID, retrieval timestamp, data class, warnings, confidence where applicable, and content hash. Never invent a confidence score when the source does not provide one.

## 9. Manifest and API requirements

The companion schema at `schemas/tool-manifest.schema.json` defines the first manifest contract. A manifest must declare:

- stable ID, semantic version, publisher/source and package digest;
- license identifier and review status;
- transport and fixed endpoint/host allowlist;
- operations with input/output schemas, risk tier, capabilities, idempotency and data categories;
- authentication mode and **secret reference names only**;
- timeout, payload limits and rate-limit defaults;
- supported platforms and minimum ULTRON version.

Manifests are declarative. They cannot include executable code, arbitrary Python import paths, shell commands or dynamic URLs. Adapter implementation is packaged separately and pinned by digest.

## 10. Implementation plan

### Phase A — contracts and policy (first implementation)
- Add manifest parser and JSON Schema validation.
- Add immutable `ToolDescriptor`, `OperationDescriptor`, `InvocationRequest`, `PolicyDecision`, `InvocationResult` types.
- Add registry storage in local SQLite; maintain connector ID/version/digest and lifecycle state.
- Add permission evaluator with deny-by-default and single-use approval tokens.
- Add audit event writer with secret-safe structured logging.
- Add tests for malformed manifests, duplicate IDs, version/digest changes, expiry, revocation and approval argument mismatch.

### Phase B — gateway and local-only test adapters
- Implement async/sync bounded invocation API, timeout, cancellation and result-size limits.
- Implement local mock connector and static resource catalogue; no network required for tests.
- Add egress policy interface with deny-all default.
- Add secret broker adapter around existing `core.secret_store`; pass handles only.
- Add redaction/data-classification hooks and model-context egress separation.
- Add fuzz/property tests for schemas, paths, URLs, redirects and oversized payloads.

### Phase C — isolated execution
- Separate trusted gateway from untrusted adapter worker.
- Use disposable worker processes, reduced environment, no inherited secrets, resource limits and OS-level identity/container/AppContainer where available.
- Add signed/pinned adapter packages, provenance verification, SBOM and dependency/license scan.
- Add network policy enforcement outside the plugin process; process-level checks alone are not a network boundary.
- Keep current WASI compute worker networkless and separate. Do not expand its host capabilities to solve connector networking.

### Phase D — first read-only integrations
- Implement the static REA catalogue and read-only article metadata adapter.
- Add World Monitor and God's Eye View only after source/feed terms and endpoints are recorded.
- Display citations, source timestamps, attribution and uncertainty.
- Run tests with mocked network responses and a controlled test endpoint; no credentials required.

### Phase E — write-capable workflows
- Add Make webhook triggers and media-service adapters only after free eligibility and data processing terms are verified.
- Add upload preview, file hash/size, destination identity, retention disclosure and fresh approval.
- Add draft-first behavior. Publishing remains a separate action with fresh approval.
- Add revoke/disconnect and remote deletion status.

### Phase F — operations and hardening
- Add connector health, rate limits, circuit breakers, queue/backoff, cancellation and safe recovery.
- Add security review, dependency audit, SBOM, threat-model review, egress tests, sandbox escape tests and Windows-specific permission tests.
- Add HUD views for installed/discovered, disabled/enabled, permissions, last activity, external data sharing and revoke.
- No connector becomes enabled by default after upgrade.

## 11. Required test gates

- Unknown connector, operation, host, capability or schema field is denied.
- Model-generated arguments cannot alter policy, permissions, endpoint allowlists or spend ceiling.
- Missing, expired, reused, mismatched or revoked approval is denied before side effects.
- Secret values never appear in model context, plugin input, audit logs, exceptions or UI.
- Private, loopback, link-local and metadata-service destinations are blocked; redirects and DNS rebinding are tested.
- Data-classification policy blocks D2/D3 egress unless a separately reviewed exception exists; D3 remains excluded from connector/model content.
- Strict ₹0 mode blocks paid/unknown pricing, checkout, subscriptions and overages; quota exhaustion never triggers paid fallback.
- Read-only requests can retry safely; writes are not replayed after ambiguous failures.
- Cancellation and worker termination leave no persistent process or credential material.
- Connector output prompt injection cannot call tools or modify system policy.
- Every successful or denied invocation produces a redacted audit event.
- CI tests run offline with deterministic mocks. Live provider tests are opt-in and never require a real credential in CI.

## 12. Acceptance criteria for the foundation

The foundation is ready for its first real integration only when:

1. A local manifest can be discovered, validated, reviewed, enabled and revoked.
2. A mock operation can be invoked only through the Gateway.
3. Policy decisions and approvals are enforced independently of model output.
4. The same request is denied when its target, payload or connector version changes after approval.
5. No network egress occurs for the mock/local test path.
6. Logs and audit records contain no secret values or raw sensitive payloads.
7. A connector can be disabled immediately and cannot be re-enabled by an agent.
8. All tests pass on supported Windows and Python versions.
9. The UI accurately shows whether data remains local or leaves the device.
10. No integration can initiate payment or paid-plan activation while strict ₹0 mode is enabled.

## 13. Explicit non-goals

- No unrestricted "AI can call anything" tool execution.
- No arbitrary shell, Python, browser-profile or filesystem access for third-party plugins.
- No automatic account signup, identity rotation, quota evasion or hidden paid fallback.
- No upload or publishing without exact, fresh user approval.
- No individual tracking, face recognition or safety-critical operational use of public OSINT maps.
- No claim that open-source, free-tier or self-hosted automatically means private.
