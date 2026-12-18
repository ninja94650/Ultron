# PRAMĀTMAN

**PRAMĀTMAN** is the unified personal AI assistant evolving from the existing ULTRON codebase. It brings together four cooperating pillars:

- **BRAMHA** — Broad Reasoning, Analysis, Multidomain Heuristics & Action.
- **VISHNU** — Verification, Independent Supervision, Harmonization, Navigation & Upgrading.
- **RUDRA** — Risk Understanding, Detection, Remediation & Assurance.
- **SHAKTI** — Supply, Harmonization, Allocation, Knowledge, Technology & Infrastructure.

This repository is being migrated incrementally. Existing modules and internal identifiers may retain legacy `ultron` names temporarily to preserve compatibility; these are implementation details scheduled for a tested migration, not the product identity.

## Governing requirements

- **₹0 authorized spend:** no paid APIs, models, hosting tiers, storage, upgrades, overages or paid fallbacks.
- **Cloud LLM inference only:** no Ollama or other local LLM inference. Local deterministic utilities such as OCR, parsing, encryption, malware scanning, media conversion and calculations remain permitted.
- **Privacy first:** minimize external data sharing; classify data; redact secrets; isolate users and projects; do not log prompts or responses by default.
- **Honest availability:** free-tier quotas and provider limits still apply. Never bypass provider limits or terms. Queue, use another verified eligible resource, or report that service is unavailable.
- **Permission boundaries:** agent consensus never grants permission. Sensitive and destructive actions require the configured approval workflow.
- **No false guarantees:** zero leakage and unlimited third-party inference cannot honestly be guaranteed. The engineering objective is to prevent unauthorized disclosure, minimize exposure, detect incidents and communicate residual risks.

See [the PRAMĀTMAN free-resource and privacy architecture](docs/PRAMATMAN_FREE_RESOURCE_PRIVACY_ARCHITECTURE.md) for provider eligibility, data classification, cost enforcement, migration requirements and acceptance gates.

## Four-pillar operating model

| Pillar | Responsibility |
|---|---|
| BRAMHA | Understand, reason, research, plan, create and perform authorized actions |
| VISHNU | Independently reason, verify evidence, supervise, preserve continuity and improve |
| RUDRA | Detect risks and faults, enforce security, coordinate remediation and verify recovery |
| SHAKTI | Govern provider/model resources, free quotas, scheduling, storage, tools and infrastructure |

A separate policy enforcement point remains the sole authority for tool permissions. SHAKTI cannot authorize spending or bypass security controls; RUDRA cannot grant itself permissions.

## Current repository status

This is an incremental migration, not a claim that all four pillars or privacy controls are already implemented. The existing application contains voice, desktop UI, memory, reminders, screen-vision and LangGraph workflow components. Each will be audited and migrated behind tests rather than removed blindly.

- Architecture baseline: `docs/PRAMATMAN_FREE_RESOURCE_PRIVACY_ARCHITECTURE.md`
- Development branch: `feat/pramatman-free-resource-privacy-foundation`
- Production deployment: not performed by this migration.
- Production branch: unchanged by this branch's branding work.

## Development

The project currently retains legacy Python module and command identifiers pending compatibility-tested migration. Install and test instructions will be updated as the packaging and inference migration is implemented. Do not follow legacy ULTRON/Ollama setup instructions from older commits.

## Naming and compatibility

The product name is **PRAMĀTMAN** (ASCII fallback: `PRAMATMAN`). Repository and application branding are being migrated. Existing imports, database paths, environment variables, desktop updater identifiers and installer metadata must be migrated with compatibility handling so existing user data and installations are not silently broken.

## Security

Report vulnerabilities privately to the repository owner. Never commit API keys, access tokens, private user data, production credentials or unredacted diagnostic bundles.
