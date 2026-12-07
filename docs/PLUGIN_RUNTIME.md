# ULTRON Plugin Runtime Foundation

## Current status

ULTRON currently supports declarative plugin discovery and permission-grant bookkeeping only. It validates each `plugins/<plugin-id>/plugin.json`, shows requested/granted capabilities, and can grant or revoke permissions after explicit approval. Grants are bound to the exact manifest SHA-256; changing the manifest invalidates previous grants. **It does not import, load, or execute plugin code.** This is intentional until an OS-isolated worker and a constrained host API are implemented.

## Manifest v1

A manifest is UTF-8 JSON (maximum 64 KB) with only these fields:

- `schema_version`: integer `1`
- `plugin_id`: lowercase identifier matching its folder name
- `name`, `version`, `description`: non-empty strings
- `permissions`: list of supported capability identifiers

Unknown fields (including executable entrypoints), duplicate permissions, unsupported capabilities, malformed JSON, and symlinked plugin roots/manifests are rejected.

## Supported permission identifiers

- `browser.read`
- `browser.interact`
- `workspace.read`
- `workspace.write`
- `system.status`
- `notifications`

These are declarations only. A permission grant does not provide a plugin with an execution path or override Guardian approval for sensitive actions.

## Safety boundary for the next phase

Before enabling executable plugins, ULTRON needs a separate worker process with OS-level filesystem/network restrictions, a narrow RPC host API, per-plugin resource limits, signed or integrity-checked packages, audit logs, cancellation, crash recovery, and permission enforcement at every host call. Python imports in the main assistant process are not a security sandbox. Until those controls exist, plugins remain metadata-only.
