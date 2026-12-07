# ULTRON plugin execution security

## Runtime model

Executable plugins are **WebAssembly WASI command modules**, not Python files. Put the module at the fixed path `plugins/<plugin-id>/plugin.wasm`. The `plugin.json` manifest must include:

- `schema_version: 1`
- `plugin_id`, matching its containing folder
- `name`, `version`, and `description`
- `permissions: ["compute"]`
- `module: "plugin.wasm"`
- `module_sha256`, the lowercase SHA-256 digest of the exact WASM file

The manifest and module digest are combined into the approval fingerprint. Changing either invalidates previously granted permissions.

## Isolation and limits

- The plugin runs in a **fresh child process** using Python isolated mode (`-I`) and a reduced environment.
- The child loads Wasmtime and instantiates only a WASI command module.
- No filesystem directories are preopened; no network/socket capability is provided; no custom ULTRON host functions or Python objects are imported (only Wasmtime's restricted WASI interface is linked).
- The only plugin input/output channels are a bounded JSON request on WASI stdin and stdout. On POSIX, custom callbacks cap stdout at 16 KiB and stderr at 4 KiB while running. On Windows, stdout is file-backed for Wasmtime compatibility and monitored by the parent; the worker is terminated if it grows beyond 16 KiB; stderr is discarded.
- Store limits: 64 MiB linear-memory budget and bounded tables/instances.
- Execution fuel: 5,000,000 units.
- Parent process wall-clock timeout: 12 seconds; timeout terminates the worker.
- POSIX workers also receive CPU-time and temporary-file-size limits. Windows workers are assigned to a Job Object with a 256 MiB process/job memory cap, a 10-second CPU-time cap, one active process, and kill-on-job-close; if Job Object assignment fails, execution is blocked.
- Input is limited to 16 KiB; final JSON responses are limited to 16 KiB; modules are limited to 8 MiB. POSIX output streams are capped during execution. Windows stdout is monitored during execution and the worker is terminated when the file crosses 16 KiB; a single write may briefly exceed the threshold before the next 20 ms parent check.
- The worker is disposable; no plugin state or cookies persist between calls.

This is a process boundary plus Wasmtime's WebAssembly/WASI capability sandbox. It is **not** a separate Windows user, Linux UID/container, or kernel security boundary. A Wasmtime/runtime vulnerability could compromise the worker process under the current user's account. Do not run untrusted third-party modules on sensitive machines until an OS account/container/AppContainer layer is added and independently tested.

## Capabilities

Only `compute` is currently executable. The older declared permissions (`browser.read`, `workspace.read`, and similar) are recognized for manifest compatibility, but cannot currently be granted or used; they do not expose host resources to a plugin. No host RPC bridge exists yet. A plugin requesting any capability beyond `compute` is not executable.

## Explicit enablement

Plugin execution is disabled by default. Install the optional runtime and opt in:

```powershell
pip install -e ".[plugins]"
```

Set `ULTRON_PLUGINS_ENABLED=true` in `.env`, then explicitly grant `compute` to a validated plugin. Every `plugin_run` call still requires a fresh action-specific ULTRON approval.

## Try the echo example

Build a minimal WASI plugin that reads one JSON request from stdin and echoes it to stdout:

```powershell
python scripts/build_example_plugin.py
```

Then set `ULTRON_PLUGINS_ENABLED=true`, start ULTRON, ask it to list plugins, explicitly grant the `compute` permission to `echo`, and run the echo plugin with a JSON payload. The permission grant and each run require approval.

## WASI module contract

Compile the module for WASI Preview 1 (wasm32-wasip1). Its `_start` function reads one JSON object from stdin and writes one JSON object to stdout. It must not expect files, network, environment variables, interactive terminal access, or persistent state.

## Future hardening before broader plugin capabilities

Add per-plugin OS identities/AppContainer or containers, signed package provenance, a versioned RPC protocol, capability-specific host-call authorization, persistent audit records, resource telemetry, and an independent sandbox escape test suite. Do not expose browser, workspace, filesystem, shell, process, or network capabilities by simply preopening directories or passing credentials into WASI.
