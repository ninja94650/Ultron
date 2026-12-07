# ULTRON Next-Generation Roadmap

**Goal:** Build a proactive desktop AI agent with powerful cloud-model intelligence, durable missions, safe computer use, privacy controls and verified outcomes.

## Non-negotiable product constraints

1. **One unified internal model API.** Users configure provider credentials once; ULTRON manages routing for chat, coding, reasoning, research and supported multimodal tasks.
2. **Free-tier-first, hard zero-spend guard.** Prefer verified free models and provider tiers. Never call paid models, consume paid credits, subscribe or upgrade automatically.
3. **Honest continuity, not fake unlimited usage.** Rotate only among enabled, eligible free providers when a quota or rate limit is reached. Respect account-level quotas and provider terms. If all are exhausted, queue, wait or report that no eligible provider is available.
4. **Privacy by explicit routing and consent.** Cloud inference sends submitted data to the selected provider. Disclose provider/model and data-sharing status; provide cloud-consent mode and sensitive-data controls.
5. **No hidden paid or cloud fallback.** Failover is allowed only among explicitly enabled routes that pass the free-only and privacy policies.
6. **No local LLM dependency.** Model-backed features use eligible cloud providers only. Local deterministic tools, SQLite storage and on-device voice utilities may continue without a model provider.
7. **Independent Guardian Core.** No model, plugin, skill, webpage or sub-agent can grant permissions, bypass approvals or disable safety controls.
8. **No false completion.** A mission is complete only after independent verification.

## Current baseline and gaps

The development branch includes cloud-only routing, OpenAI-compatible cloud clients, Google/Groq configuration, SQLite memory, task scheduling, multi-agent orchestration, Sentinel, browser automation, holographic dashboard, WASI plugin execution and screenshot-bound desktop actions.

Known gaps:
- Routing is hard-coded to a small provider set; no central registry, verified free-tier metadata, quota state or user-facing rotation history exists.
- Current failover is not governed by a central spend guard.
- Provider-specific privacy and consent need a central policy gate.
- The example environment enables cloud chat but does not provide a complete free-only enforcement guarantee.
- WASI isolation is process/resource isolation, not a separate OS identity sandbox.
- Desktop control remains screenshot/coordinate based; Windows UI Automation is a planned improvement.
- Memory provenance, retention, export/delete and durable mission supervision remain incomplete.

## Unified model architecture

### Internal gateway

Introduce a provider-independent gateway, proposed as core/llm_gateway.py, used by every model-backed feature:
- completion and streaming;
- model discovery and capability lookup;
- route/usage status;
- provider enablement and priority settings.

Provider adapters implement one shared contract and normalize responses, stream chunks, usage, errors and retry hints. Keep existing ModelRouter callers working through a compatibility adapter during migration.

### Provider registry and credentials

Initial candidate adapters: OpenRouter, Google Gemini and Groq. These are candidates, not guarantees of permanent free access.

Registry metadata includes provider ID, adapter, endpoint, model IDs, capabilities, modalities, context window, free-tier eligibility, terms URL, quota metadata and verification timestamp.

- Users explicitly enable providers and set priority.
- Store credentials in OS-protected local secret storage where available; .env is development-only.
- Never expose keys to prompts, logs, dashboard payloads, plugins or child agents.
- Verify free eligibility from reliable current provider information or explicit user confirmation, never from a model name alone.
- Ask before enabling a new provider/model or allowing a new data category to leave the device.

### Free-model router and quota-aware failover

1. Classify the task: general, coding, reasoning, brainstorming, research, vision, speech or embeddings.
2. Filter by user enablement, capability, verified free eligibility, privacy policy, context limits and quota state.
3. Rank eligible routes by task fit, reliability, latency and user preference.
4. On 429/quota errors, parse retry/reset hints, apply per-provider cooldowns and try the next eligible route.
5. Never retry a paid model, rotate accounts/keys to evade limits, or replay non-idempotent tool actions.
6. Preserve conversation context and report provider/model changes.
7. If all eligible routes are exhausted, queue/wait or report provider unavailability; never switch to local or paid inference. Never make a paid request.
8. Show quota only when provider data supports it; never invent remaining usage.

A single OpenRouter key may simplify access to multiple models, but it does not provide unlimited quota. Multi-provider routing is the extensible design.

## Privacy and data handling

Add central privacy policy and consent gates for chat, vision, speech, embeddings, rerankers, file context, diagnostics and telemetry.

Modes:
- cloud_free_first: use enabled, verified free routes under the spend guard.
- ask_before_cloud: request consent before sending a prompt or attachment to a cloud provider.
- local_only: block remote model inference.

Data rules:
- Public data may use cloud under the selected mode.
- Personal and private project data require clear disclosure and appropriate consent.
- Sensitive data is local-only by default; scoped override requires explicit user action.
- Secrets (passwords, API keys, private keys, OTPs, tokens) are excluded/redacted by default and never placed in model context.
- No telemetry or crash upload by default.
- Free cloud tiers are not assumed private; explain provider retention/training terms where known.
- Provider outage cannot override data policy or user settings.

## Architecture boundaries

| Capability | Proposed modules |
|---|---|
| Unified model API | core/llm_gateway.py, core/model_router.py |
| Provider adapters | core/providers/base.py and provider-specific adapters |
| Catalog and registry | core/provider_registry.py, core/model_catalog.py |
| Quotas and circuit breakers | core/quota_manager.py, core/circuit_breaker.py |
| Credential storage | core/secret_store.py |
| Privacy and consent | core/privacy_policy.py, core/consent.py |
| Proactive intelligence | core/event_bus.py, core/proactive_engine.py, core/proactive_rules.py |
| Memory provenance | memory/provenance.py, memory/retention.py, memory/consolidator.py |
| Durable missions | core/mission_store.py, core/mission_supervisor.py, core/mission_evidence.py |
| Windows UIA | tools/windows_uia.py, tools/computer_use_policy.py |
| Skill learning | tools/skill_recorder.py, tools/skill_evaluator.py |
| Diagnostics | core/health_report.py |

These are proposed boundaries, not claims that files already exist.

## Delivery phases

### P0 — Unified cloud/local gateway and free-only routing

Outcome: powerful cloud models are available through one internal API, while spend, quota and privacy controls prevent surprise charges and hidden data transfers.

Implementation:
- Inventory all model call sites and route them through the gateway.
- Add provider adapters and registry for OpenRouter, Gemini and Groq, subject to verified current terms.
- Add provider enablement, credential storage and model capability metadata.
- Route coding, reasoning, brainstorming, research and multimodal tasks by capability and quality.
- Enforce ULTRON_MAX_SPEND=0. Reject paid models, paid endpoints, credits and automatic upgrades even if keys exist.
- Add rate-limit parsing, retry-after handling, cooldowns, circuit breakers and free-route rotation.
- Respect provider account limits; never rotate identities to evade quotas.
- When all free routes are exhausted, queue/wait or report unavailability. No local model fallback.
- Add cloud_free_first, ask_before_cloud and local_only modes.
- Preserve existing features without adding a local LLM dependency.

Acceptance tests:
- Paid/unknown routes are rejected before network access.
- A 429 safely switches to the next eligible provider and respects reset metadata.
- Disabled or unverified models are never selected.
- Exhausted routes never cause paid fallback.
- Credentials never appear in logs, prompts, UI payloads or tests.
- local_only makes zero cloud requests across all model paths.
- Cloud mode discloses provider/model and data-sharing status.
- Existing chat, agent, coding, vision and local tests remain green.

### P1 — Event-driven proactive intelligence

Local event bus, opt-in watchers, quiet hours, suggestions-only behavior, duplicate suppression and prompt-injection resistance. Consequential actions still require separate approval.

### P2 — Living memory

Add provenance, project scope, retention, reviewable consolidation, contradiction handling, export/correct/delete and secret exclusion. Use SQLite and optional local embeddings.

### P3 — Durable Mission Control

Persist plans, dependencies, checkpoints, approvals, retries and artifact hashes. Resume only safe idempotent steps; propagate cancellation; verify deliverables.

### P4 — Reliable computer use

Add Windows UI Automation with screenshot fallback, fresh observations, action-bound approvals, stale-target detection and verified postconditions.

### P5 — Skill learning and diagnostics

Record approved workflows with pre/postconditions, dry-run before replay, evaluate in sandboxed workspaces and require approval for self-repair patches.

### P6 — Optional companion ecosystem

Start with authenticated local-network pairing and encrypted messages. Keep camera/microphone off until explicitly invoked; use local Home Assistant APIs where possible.

## Cost and dependency policy

- No paid APIs, credits, subscriptions, mandatory hosted databases or analytics SDKs.
- Free availability, limits, model support and terms must be re-verified before enabling providers.
- SQLite remains the local state store; model inference is cloud-only.
- Pin dependencies, review licenses, scan packages and produce an SBOM.

## Priority order

1. P0 unified gateway, free-only guard, quota-aware rotation and privacy controls.
2. P3 durable Mission Control.
3. P1 proactive engine.
4. P2 provenance-aware memory.
5. P4 Windows UIA.
6. P5 skill learning and diagnostics.
7. P6 companion ecosystem.

## Definition of done

- Every model call uses the gateway; no hidden provider bypass remains.
- Tests prove paid routes are blocked, quotas respected and rotations transparent.
- Cloud-only modes disclose destinations/data classes; local_only blocks model inference entirely.
- Guardian Core authorizes mutations independently of model output.
- Documentation lists data accessed, stored, transmitted and deletion behavior.
- CI passes on supported platforms.
- No merge or production release until the user reviews the PR.
