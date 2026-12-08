# ULTRON Connector Runtime — implementation status

## Implemented
- Typed manifest parsing; duplicate IDs, malformed hashes, non-HTTPS source URLs, unsupported transports and invalid operation schemas are rejected.
- Manifest loading is metadata-only and never imports connector packages.
- Gateway is deny-by-default. An adapter must be attached and explicitly enabled by a user-confirmed action.
- Input/output validation uses a deliberately small JSON-schema subset.
- Tier 2+ and operations marked fresh-approval require a short-lived, single-use approval bound to canonical argument hash.
- Tier 4 is prohibited in strict zero-spend mode.
- Request/response size limits, timeout context, cancellation-event propagation, redaction and minimal audit events are implemented.
- Nine-resource metadata catalogue added. Four entries are read-only reference links; Make, ViralityAI and Munch remain disabled pending review; VSLabs and Playto remain quarantined.
- Disposable worker starts only one fixed built-in entrypoint, uses a temporary working directory, minimal environment, bounded IO and process termination. POSIX CPU/file/FD limits are best-effort.

## Security limitations
This worker is process isolation, **not a complete OS sandbox**. Python subprocess isolation does not guarantee network denial or filesystem confinement. Before untrusted code is enabled, add a dedicated unprivileged OS identity plus Windows AppContainer/Windows Firewall rules, or Linux namespaces/seccomp/cgroups and a dedicated UID. The current worker has no network action and accepts only a health-check payload.

Gateway timeout and cancellation are cooperative for in-process adapters; arbitrary adapter code can ignore them. Untrusted or blocking adapters must run in the worker. The HTTPS destination helper validates hostname allowlists and DNS/IP ranges, but is not a transport implementation and does not defeat DNS rebinding without IP pinning and redirect revalidation.

## Integration status
No live API adapters, OAuth, media uploads, browser sessions, publishing, external account connections or credentials are enabled. World Monitor and God's Eye View are catalogue links, not live data integrations. No third-party calls are made.

## Zero spend and privacy
No paid APIs, trials, subscriptions or fallback paths are implemented. A free tier is not presumed private. Before enabling any vendor, verify API availability, pricing, retention, subprocessors and current terms. Connector output must not be copied into cloud-model prompts without a separate egress decision.
