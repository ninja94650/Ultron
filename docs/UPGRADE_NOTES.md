# ULTRON → complete assistant: upgrade notes

Run `python main.py --diagnostics` first (a "systems check": dependencies, mic, Ollama models, config).
Run the tests with `python -m unittest discover -s tests -t .` (52 tests, no hardware needed).

## What you can now do

| Say / type | What happens |
|---|---|
| *double clap* | HUD opens, "Yes, sir?", listens until you stop talking |
| "Ultron, what's on my screen?" / "why is this failing?" | Screen capture → vision model; debug / ui / security / read modes; "what about the second error" reuses the same capture |
| "Build me a booking app with login" | Confirms by voice ("Shall I proceed?"), then runs the LangGraph pipeline and announces the result |
| "Remind me to call mom in 10 minutes", "set a timer for 5 minutes", "wake me at 6:30" | Persistent reminders (survive restarts; missed ones are announced on boot) |
| "Remember that my demo is on Friday" / "what do you remember about my demo?" | Stored as *Personal Facts* (searchable in the memory viewer) |
| "Open Chrome", "open github.com", "search for FastAPI JWT auth" | Allow-listed launches only |
| "System status", "who's listening on my network?", "turn off the sentinel" | psutil health, listening-port report, background monitoring on/off |
| "Summarise my clipboard", "weather in Bengaluru", "daily briefing", "stop" | …as expected |
| anything else | Tool-using language model (Ollama first, cloud fallback) |

Proactive (JARVIS-style): the **Sentinel** warns about sustained CPU/RAM/disk/battery problems and **new listening ports**.
After ULTRON asks you a question, or after any spoken reply (conversation mode), it listens again without a clap.

## Files

New: `core/assistant.py` (brain), `core/intents.py` (offline router), `core/chat_llm.py`, `core/timeparse.py`,
`core/scheduler.py`, `core/sentinel.py`, `tools/system_tools.py`, `triggers/hud.py`, `tests/`, `.env.example`.
Upgraded: `core/persona.py`, `voice/tts_engine.py`, `tools/screen_vision.py`, `memory/store.py`,
`triggers/clap_listener.py`, `triggers/tray_ui.py` (surgical patch, all your preset/memory UI preserved), `main.py`.
Public APIs of the old modules are preserved (`ULTRON_JARVIS_PERSONA`, `analyze_screen`, every `UltronMemoryStore` method,
`UltronVoiceEngine.speak/interrupt/shutdown`, `DoubleClapListener(on_double_clap, on_transcript, on_status)`,
the `build_ultron_graph(...)` call, and every `UltronDesktopUI` callback).

## Bugs fixed in the existing code

1. **Error dialogs never appeared** in the memory viewer / preference modal: closures referenced `exc` after its `except` block ended
   (Python deletes it), raising `NameError`. Fixed, with a regression test.
2. **Tk was called from worker threads** (`win.after`, `winfo_exists`), an intermittent-crash source. Everything now goes through a queue (`_ui_call`).
3. **Importing a memory backup duplicated every entry** every time. Now de-duplicated by content hash (legacy databases are migrated automatically).
4. **SQLite connections were never closed** (`with conn` only commits).
5. **Second microphone stream**: `sd.rec` while the clap stream was open fails on some audio back-ends; now a single stream feeds clap detection, VAD and recording.
6. **ULTRON could hear itself** (TTS audio re-triggering claps). The mic now knows when ULTRON is speaking.
7. Editing a memory silently overwrote its creation time (kept as-is because your UI labels it "Updated").

## Security model (this is a security workstation, so it matters)

* App launching is **allow-list only**; no shell strings built from speech or model output. URLs: http(s) only.
* Risky tools (`start_mission`, `forget`) require a spoken/typed **yes**, always for voice (unless the UI's auto-run box is ticked), and **always**
  after the model has read untrusted content (clipboard, screen, web). Text hidden in a web page or on screen cannot silently start a mission (tested).
* `VISION_PROVIDER=ollama` guarantees screenshots never leave the machine. With `auto` and a `CLOUD_API_KEY` set, screenshots go to the cloud first (same as v1).
* Wake word is **off** by default; when on, room speech is transcribed locally (not stored).

## Verified vs. not verified (honest status)

Verified here by automated tests (52): intent routing, time parsing, reminders, memory store (+migration), assistant flow incl. confirmations and
injection guards, TTS queue/interrupt state machine, clap detector + VAD on synthetic audio, screen-vision provider logic, the full `main()` wiring with
a fake UI, and the Tk event plumbing against a mocked `tkinter`.

**Not verifiable in my sandbox, so please try these once on your machine:**
* Real microphone behaviour: clap thresholds depend on your mic and room, so run `python -m triggers.clap_listener --calibrate` and adjust `CLAP_*` in `.env`.
* Real speaker output (pyttsx3 voices / cloud TTS), Whisper accuracy, and the HUD's look and animation (layout was reviewed, not seen).
* Live Ollama/cloud calls: default chat model is `qwen2.5:7b-instruct` (`ollama pull qwen2.5:7b-instruct`); any instruction-following model works.
* The weather tool (needs internet; fails gracefully) and app launching on your OS (Windows/macOS/Linux command tables are standard but untested live).
* Your `core/model_router.py`, `core/orchestrator.py`, `tools/skills_manager.py`, `tools/workspace_writer.py` were not in the bundle; `main.py` calls them exactly as before.

## Tuning cheatsheet

* Too many false claps → raise `CLAP_THRESHOLD` / `CLAP_MIN_CREST`. Missed claps → lower them.
* Cuts you off mid-sentence → raise `VOICE_SILENCE_SEC`. Slow to stop → lower it.
* Want the old behaviour (voice only fills the request box) → `ULTRON_VOICE_MODE=request_box`.
