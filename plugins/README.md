# ULTRON plugins

Executable plugins must be WebAssembly command modules compiled for WASI Preview 1. ULTRON never imports Python plugin code.

## Manifest

Each plugin lives in `plugins/<plugin-id>/` and contains `plugin.json` plus `plugin.wasm`:

```json
{
  "schema_version": 1,
  "plugin_id": "sample-compute",
  "name": "Sample Compute",
  "version": "1.0.0",
  "description": "A small stateless computation plugin",
  "permissions": ["compute"],
  "module": "plugin.wasm",
  "module_sha256": "REPLACE_WITH_LOWERCASE_SHA256_OF_PLUGIN_WASM"
}
```

The module path is fixed; symlinks and path traversal are rejected. The manifest and module digest form the approval fingerprint. Changing either invalidates previous grants.

## Capabilities

Only `compute` is executable today. The existing identifiers `browser.read`, `browser.interact`, `workspace.read`, `workspace.write`, `system.status`, and `notifications` are reserved for future use. ULTRON refuses grants for them and they do not expose host resources to plugin code. Plugins requesting any of those capabilities cannot execute until a host API and per-call authorization layer exists.

Install `pip install -e ".[plugins]"`, set `ULTRON_PLUGINS_ENABLED=true`, and grant `compute` explicitly. Each `plugin_run` requires fresh approval.

See `docs/PLUGIN_RUNTIME.md` for the isolation boundary and limitations.
