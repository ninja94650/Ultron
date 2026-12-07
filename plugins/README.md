# ULTRON plugins

Place each plugin in its own folder containing a `plugin.json` manifest. Current ULTRON only discovers and validates manifests and records explicit permission grants; it does **not** import or execute plugin code.

Example manifest:

```json
{
  "schema_version": 1,
  "plugin_id": "sample-reader",
  "name": "Sample Reader",
  "version": "1.0.0",
  "description": "A sample read-only integration manifest",
  "permissions": ["workspace.read", "browser.read"]
}
```

Supported permission identifiers:
- `browser.read`
- `browser.interact`
- `workspace.read`
- `workspace.write`
- `system.status`
- `notifications`

Unknown capabilities, executable entrypoints, symlinked plugin roots, and malformed manifests are rejected. Permission grants are stored locally under ULTRON's data directory. Granting permissions does not enable code execution; a future isolated worker must enforce these grants before plugins can run.
