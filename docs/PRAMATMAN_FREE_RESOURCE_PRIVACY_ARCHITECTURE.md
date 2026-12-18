# PRAMĀTMAN Free Resource & Privacy-First Architecture

**Status:** Architecture baseline / implementation contract  
**Repository:** `ninja94650/Ultron`  
**Branch:** `feat/pramatman-free-resource-privacy-foundation`  
**Scope:** Establish a ₹0 authorized-spend objective, free-tier resource governance, provider privacy gates, and migration requirements. This document does not claim that provider integrations or security controls are already implemented.

## 1. Governing requirements

1. Authorized incremental spend is **₹0**. No paid API, paid model, paid hosting tier, paid storage, paid add-on, or paid fallback may be activated.
2. No artificial application-level conversation or project cap where technically and operationally feasible. Third-party quotas, rate limits, context limits, storage ceilings, and fair-use rules remain binding.
3. Never bypass quotas, rotate identities to evade provider limits, or violate provider terms. On exhaustion, queue, use another independently eligible free resource, use a non-AI local deterministic capability, or report unavailability.
4. Cloud LLM inference only. Do not use Ollama or other local LLM inference. Local deterministic utilities (OCR, parsing, encryption, scanning, media conversion, search, calculations) are allowed.
5. No provider is trusted merely because its API is free. Privacy, retention, training, region, subprocessors, terms, model license, and security controls must be reviewed.
6. Never claim zero leakage or unlimited third-party service. The engineering objective is to prevent unauthorized disclosure, minimize exposure, detect incidents, and report residual risk honestly.
7. No production deployment, paid resource activation, destructive migration, or secret rotation without explicit user approval.

## 2. Four-pillar responsibilities

- **BRAMHA — Broad Reasoning, Analysis, Multidomain Heuristics & Action:** user-facing intelligence, research, planning, creation, and authorized execution.
- **VISHNU — Verification, Independent Supervision, Harmonization, Navigation & Upgrading:** independent analysis, evidence-based review, system supervision, continuity, and improvement. It must not treat agreement as proof.
- **RUDRA — Risk Understanding, Detection, Remediation & Assurance:** security policy enforcement, threat and fault detection, containment, remediation coordination, and recovery verification. It cannot grant permissions to itself or bypass approvals.
- **SHAKTI — Supply, Harmonization, Allocation, Knowledge, Technology & Infrastructure:** provider/model registry, free-quota verification, scheduling, compute/storage/tool allocation, health monitoring, and resource optimization.

A separate policy enforcement point remains the sole authority for tool permissions. Agent consensus never grants permission.

## 3. Provider registry and eligibility gate

Every provider/model entry must carry:

- provider and exact model identifier;
- endpoint and supported capabilities;
- pricing status and currency;
- free allowance, reset window, rate limits, context limits, and fair-use terms;
- privacy policy URL and last-reviewed timestamp;
- input/output retention, training use, abuse-monitoring exceptions, region, subprocessors, and deletion terms;
- model license and permitted use;
- health, latency, error rate, and last successful check;
- verification evidence and reviewer;
- status: `candidate`, `verified_free`, `restricted`, `disabled`, or `expired`.

A resource may be routed production user data only when it is verified free, within quota, healthy, capable, license-compatible, and meets the data classification's privacy policy. Unknown, stale, conflicting, or expired information means **disabled** for that data class.

### Initial candidates (not pre-approved)

- Google Gemini API / AI Studio: candidate for public or low-sensitivity tasks only until current free-tier data-use and retention terms are reviewed. Never assume free-tier prompts are private.
- GroqCloud: candidate subject to account eligibility, exact model availability, quota, current data controls and retention exceptions.
- OpenRouter free models: candidate for public/low-sensitivity tasks only; evaluate upstream model provider and routing/data policies for each model.
- Cloudflare Workers AI: candidate only for models and usage demonstrably covered by free allowance; hard-block paid usage.
- SambaNova Cloud, Z.AI/GLM, NVIDIA hosted endpoints, Cohere and other providers: discovery candidates only; no production routing until all gates pass.

The candidate list is not a promise of permanent free access. Revalidate pricing and terms on a schedule and before enabling a new model. Never copy quotas from marketing pages into runtime assumptions without dated evidence.

## 4. Data classification and routing

| Class | Examples | External inference rule |
|---|---|---|
| Public | Public webpages, public documentation | Allowed through verified free providers |
| Private | Personal conversations, private project code/files | Deny by default; allow only after explicit policy review and user-configured provider approval |
| Highly sensitive | Passwords, API keys, authentication tokens, payment identifiers, confidential records | Never send to third-party LLMs by default; redact secrets and use deterministic local processing |

Additional requirements:

- Minimize context to the task; do not broadcast prompts to all providers.
- Strip credentials, tokens, private keys, and unrelated personal data before model calls.
- Do not include secrets in prompts, telemetry, traces, crash reports, or support bundles.
- External transfer must be visible and controllable; private-data provider approval must be explicit.
- Provider refusal, timeout, quota exhaustion, or outage must preserve the user's draft and task state.
- No blind retry or failover after a request may have executed a side effect.
- Provider failover is disabled by default and must re-evaluate data policy for the destination provider.

## 5. Zero-cost enforcement

Implement a central cost policy at the AI gateway and resource provisioning boundary:

- default-deny all unknown providers, models, plans, and resource classes;
- allow only registry entries with verified zero marginal cost under the current account/plan;
- block paid endpoints, paid models, paid overages, auto-upgrades, and billing-enabled fallbacks;
- require a hard stop before any resource can incur a charge;
- do not treat promotional credits or trials as permanent free capacity;
- monitor quota and storage consumption with conservative safety margins;
- expose estimated cost as ₹0 only when verified; otherwise show **cost status unknown — blocked**;
- keep infrastructure choices replaceable and require an explicit user approval before changing plan or accepting charges.

## 6. Privacy and security controls

Required architecture controls before private-data cloud routing:

1. TLS in transit and encrypted storage/backups.
2. Strong authentication, session revocation, least privilege, and server-side authorization.
3. Tenant, user, and project isolation at every API and database boundary; test RLS and IDOR.
4. Secrets stored in a dedicated vault or protected server-side environment; never in browser bundles, repository files, logs, or model context.
5. Data minimization, retention schedules, export, deletion, and backup-expiry behavior documented.
6. No prompt/response logging by default. Operational telemetry must redact payloads and identifiers.
7. File-type validation, size limits, malware scanning, and safe extraction for uploads.
8. Audit records for sensitive reads, exports, provider transfers, permission decisions, and deletion operations.
9. Prompt-injection defenses: treat retrieved documents, web pages, tool output, and model output as untrusted input.
10. Independent security testing, incident response, recovery tests, and documented residual risks.

Encryption at rest and a provider's zero-data-retention setting do not equal end-to-end encryption. A hosted provider receiving plaintext can process that plaintext. Highly sensitive data must remain outside external inference unless a separately reviewed architecture explicitly authorizes otherwise.

## 7. Resource ecosystem

Use a small core and optional replaceable adapters. Do not install every tool pre-emptively.

| Area | Preferred candidates | Adoption condition |
|---|---|---|
| API/backend | Existing Python application; FastAPI only if justified | Reuse existing architecture first |
| Database | Existing SQLite for desktop; PostgreSQL/Supabase only if cloud sync is approved | Verify free limits, pause policy, backups, RLS and billing controls |
| Object storage | Local encrypted storage initially; R2 as optional cloud adapter | Verify free allowance and hard billing controls |
| Memory search | SQLite FTS; pgvector if PostgreSQL is adopted | Embeddings must obey data classification |
| Workflow orchestration | Existing LangGraph integration | Keep approval interrupts and bounded retries |
| File extraction | PyMuPDF, Apache Tika, Tesseract | Local deterministic processing; sandbox parsers |
| Malware/security | ClamAV, Trivy, Gitleaks, Semgrep, OSV-Scanner, OWASP ZAP | Pin versions, scan outputs, review license and CI runtime |
| Authorization | Existing permission layer; OPA only if complexity justifies it | Central policy enforcement remains authoritative |
| Observability | OpenTelemetry with redaction; Prometheus/Grafana if self-hosting is practical | No prompt/response payload collection |
| Testing | pytest/unittest, Ruff, type checker, Playwright where UI exists | Must run in CI without paid dependencies |

Free-tier infrastructure is not automatically cost-free at scale. Supabase, Cloudflare, GitHub Actions, and any other host must be evaluated against current plan limits, inactivity behavior, storage/egress costs, backup availability, and account billing settings before production use.

## 8. Routing algorithm contract

The router must:

1. classify task capability and data sensitivity;
2. redact secrets and minimize context;
3. load only currently verified provider entries;
4. filter by zero-cost eligibility, free quota, health, model capability, license, and privacy class;
5. rank remaining candidates by task quality, independent-provider value, latency, quota headroom, and reliability;
6. record provider/model selection metadata without prompt content;
7. execute with bounded timeouts and safe retry rules;
8. preserve state and disclose degraded/unavailable status if no candidate qualifies.

No eligible provider means no external request. Do not silently downgrade privacy or activate paid services.

## 9. Migration requirements from current ULTRON

The current repository documentation describes Ollama-first/local model inference and optional cloud failover. This conflicts with the new policy and must be migrated carefully:

- remove Ollama as a chat, vision, embedding, or other LLM inference dependency;
- retain local deterministic utilities where appropriate;
- replace implicit provider selection with a central capability-aware gateway;
- disable provider failover by default and add per-provider privacy classification;
- remove or rewrite Ollama installation/pull instructions and obsolete model variables;
- ensure no secrets are copied from desktop environment files to browser or cloud storage;
- preserve existing voice, desktop, Mission Control, workflows, and security approvals where compatible;
- do not remove features until their replacements pass regression tests.

## 10. Acceptance gates

### Cost
- [ ] Tests prove unknown and paid providers/models are blocked.
- [ ] Tests prove quota exhaustion never triggers paid fallback.
- [ ] Tests prove no account upgrade or billing activation occurs.
- [ ] Every enabled resource has current dated free-tier evidence.

### Privacy
- [ ] Public/private/highly-sensitive classification is enforced before provider calls.
- [ ] Private and sensitive data are not sent to unapproved providers.
- [ ] Secrets are redacted and never appear in logs/traces/browser bundles.
- [ ] Cross-user and cross-project isolation tests pass.
- [ ] Data export/deletion and backup-retention behavior are tested.
- [ ] Provider retention/training/subprocessor terms are recorded for every enabled route.

### Reliability and security
- [ ] Quota, outage, timeout, and malformed-response behavior preserves task state.
- [ ] No unsafe retry after a possible side effect.
- [ ] Permission checks occur immediately before tool execution.
- [ ] Unauthorized operations are blocked in tests.
- [ ] Security scans and regression suites pass with evidence.
- [ ] Production deployment remains gated by explicit user approval.

## 11. Phased implementation

1. **Repository baseline:** map code, tests, current provider calls, storage, memory, secrets, and desktop/cloud boundaries.
2. **Policy and registry:** typed provider/model/resource schemas, data classes, zero-cost eligibility, dated evidence.
3. **Central gateway:** all model calls routed through one interface; no implicit paid fallback.
4. **Provider adapters:** add one provider at a time, starting with a privacy-reviewed low-sensitivity route.
5. **Privacy controls:** redaction, isolation, audit metadata, retention, export/deletion.
6. **Pillar integration:** BRAMHA/VISHNU independent reasoning; RUDRA enforcement; SHAKTI scheduling and resource health.
7. **Testing:** quota, privacy, isolation, prompt injection, failover, outage, recovery, Python 3.10/3.12 and Windows regression.
8. **Release gate:** publish evidence and known limitations; do not deploy without user approval.

## 12. Truthfulness requirements

Never describe a resource as unlimited, permanently free, private, zero-retention, or secure without current evidence. Distinguish architecture intent from implemented controls and tested behavior. Report provider participation, security status, quota status, and task completion accurately.
