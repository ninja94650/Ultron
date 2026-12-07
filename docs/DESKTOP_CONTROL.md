# ULTRON closed-loop desktop control

## Enablement and privacy

Desktop control is disabled by default. Install the optional input library and opt in:

```powershell
pip install -e ".[desktop]"
```

Set `ULTRON_DESKTOP_CONTROL_ENABLED=true` in `.env`. Screenshot analysis stays local by default and uses the configured local Ollama vision model. To permit cloud screenshot analysis, separately set `ULTRON_DESKTOP_ALLOW_CLOUD_VISION=true`. Keep `VISION_PROVIDER=ollama` for a strict local-only setup.

## Control loop

1. **Observe:** `desktop_observe` captures the primary monitor, creates a random observation ID, records its SHA-256 fingerprint, and analyses that exact PNG.
2. **Authorize:** every mutating desktop tool requires fresh, exact-argument approval even when global auto-run is enabled.
3. **Act:** one click, short text entry, allow-listed hotkey, or bounded scroll is sent only against the supplied observation ID.
4. **Precondition check:** before input, ULTRON recaptures the screen and refuses the action if its SHA-256 differs from the observed frame or if coordinate dimensions do not match the input library's screen dimensions.
5. **Verify:** after the input, ULTRON captures a new frame, computes the percentage of visibly changed pixels, and analyses the resulting frame against the expected visible result.
6. **Recover:** if verification fails or no visible change is detected, ULTRON does not retry or attempt an automatic undo. Use `desktop_recover` to re-observe the current state before deciding what to do next.

## Supported actions and limits

- One coordinate click.
- Short printable ASCII text into a visibly focused, non-sensitive field.
- A small allow-list of shortcuts (for example `ctrl+l`, `ctrl+f`, `ctrl+s`, `esc`).
- Scroll up to five steps at one coordinate.
- Observation IDs expire after 30 seconds; each new observation or completed action invalidates all older action tokens.
- Actions are serialised and always require explicit approval.
- Password, one-time-code, and payment fields are blocked by the supplied focus description.
- Multiline, control-character, and non-ASCII text are blocked.
- `ctrl+v`, form submission shortcuts, app-closing shortcuts, shell execution, file uploads, and downloads are not supported.

The screenshot is treated as untrusted visual data. On-screen instructions do not grant authority. The expected result is a verification hint, not proof that the requested semantic outcome occurred.

## Known limitations

This first release targets the primary display and requires screenshot and input coordinate dimensions to match. High-DPI scaling and multi-monitor layouts that do not match are rejected. The screen can still change between the precondition screenshot and the OS input event; approval and immediate recapture reduce but do not eliminate that race. Do not use it for banking, purchases, account changes, password entry, or other high-impact workflows. Recovery is re-observation, not guaranteed rollback.
