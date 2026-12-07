# ULTRON Cloud/Local Model and Data Policy

## Product promise

ULTRON provides one unified internal model API. Users configure provider credentials once; ULTRON selects enabled providers and models according to task fit, availability, quota state, privacy settings and a hard zero-spend policy.

Cloud models are the only model route for demanding coding, reasoning, research, brainstorming and vision when an eligible free tier is available. ULTRON has no local LLM, local embedding or local model fallback.

This is a target until runtime enforcement and tests are implemented. Do not advertise guarantees that have not been verified.

## Cost policy: hard zero-spend

- ULTRON_MAX_SPEND=0 is a hard policy, not a preference.
- Never call paid models, paid endpoints, paid fallback routes or automatic upgrades.
- Never buy credits, subscribe or incur charges automatically.
- Only use models/endpoints whose free eligibility is explicitly verified for the configured account and current provider terms.
- Free tiers have finite quotas, rate limits and changing availability. Obey account-level limits.
- Do not rotate accounts, keys, identities or organizations to evade quotas or provider restrictions.
- When eligible free routes are exhausted, queue/wait for reset or report that no eligible cloud model is available. Do not claim unlimited inference.
- Catalog entries record provider, model ID, free eligibility, verification time, terms URL, modalities, context limits and known quota metadata.

## Unified gateway

All model-backed features call one internal gateway. Provider-specific SDKs and HTTP clients belong only inside adapters.

Normalize completion/streaming responses, provider/model identity, usage metadata, rate-limit/reset hints, timeouts, quota exhaustion and policy-blocked errors.

No chat, agent, coding, research, vision, speech, embedding or tool-planning feature may bypass the gateway.

## Provider and credential policy

Candidate adapters: OpenRouter, Google Gemini and Groq. No Ollama or other local inference backend is supported. Availability, terms, supported models and free quotas must be re-verified before enabling.

- Users explicitly enable providers and set priority.
- Store credentials in OS-protected local credential storage where available. .env is development-only and must be excluded from version control.
- Keys never appear in prompts, logs, telemetry, dashboard payloads, crash reports, plugin environments or test snapshots.
- Do not scrape credentials from browsers or other applications.
- A model is not considered free based only on its name.

## Routing and failover

- Route by task: general conversation, coding, advanced reasoning, brainstorming, research, vision, speech or embeddings.
- Filter by provider enablement, free eligibility, capability, context limits, quota state and data policy.
- Rank eligible routes by task quality, reliability, latency and user priority.
- On rate limits, parse reset hints, apply cooldowns and try the next eligible route.
- Retry only safe, idempotent inference requests. Never replay external tool actions.
- Preserve conversation context while respecting provider limits.
- Display model/provider changes in the activity log.
- If no route remains, queue/wait or report provider unavailability. Never silently switch to local or paid inference.

## Privacy and data classification

Cloud inference transmits submitted prompts and attached context to the selected provider. A free tier does not automatically mean private, confidential or zero-retention.

Modes:
- cloud_free_first: use enabled, verified free cloud routes under the spend guard.
- ask_before_cloud: request consent before sending prompts or attachments to a cloud provider.
- local_only: block all remote model inference.

Data rules:
- Public data may use cloud under the selected mode.
- Personal and private project data require clear disclosure and appropriate consent.
- Sensitive data is local-only by default; scoped overrides require explicit user action.
- Secrets (passwords, API keys, private keys, OTPs and session tokens) are excluded/redacted and never placed in model context.
- Users can exclude folders, files, tools and memory categories from cloud context.
- Show provider, model, data categories and attachments before first use and whenever destination/scope changes.
- Do not label providers private without verifying current contractual and technical terms.
- Memory and mission history remain local unless explicitly exported.

## Other network paths

- Telemetry, analytics, crash uploads and remote diagnostics are off by default.
- local_only blocks model inference; no local LLM fallback exists.
- Model downloads and application updates are separate user-initiated transfers with destination/purpose disclosure.
- Browser access is distinct from model inference and remains subject to Guardian Core.
- No provider can grant itself access to local files, tools, desktop control or secrets.

## Security boundary

Guardian Core is independent of model output. Model text, provider responses, tool suggestions and retrieved web content are untrusted input.

- Models cannot change provider allowlists, spend limits, privacy mode or approval rules.
- Models cannot approve their own tool calls.
- Every consequential tool action requires existing permission and approval checks.
- Provider credentials are never passed to plugins or child agents.
- Restrict model adapter egress to configured provider endpoints where practical.

## Required verification

- Paid/unknown model is rejected before network access.
- Zero-spend policy holds even if a paid API key is configured.
- Rate-limit response rotates only to another enabled, verified free route.
- Provider reset metadata and account-level limits are respected.
- Exhausted free routes never attempt paid fallback.
- local_only produces zero model-provider egress.
- Sensitive/secret data is blocked or redacted before cloud transmission.
- Credentials are absent from logs, prompts, telemetry and dashboard responses.
- Provider/model switches and data-sharing disclosures are visible.
- Tests cover timeout, 401, 403, 429, 5xx and ambiguous request failures.

## User-facing truth

ULTRON can make model availability feel smoother by routing among multiple legitimate free tiers. It cannot create unlimited free quota. If all providers exhaust their limits, ULTRON must wait, queue or use an explicitly selected local model.
