# Ultron AI Chat Export

## 1. Whisper Voice-to-Text Command Recorder (`triggers/clap_listener.py`)
- Added double-clap detection (`DoubleClapListener`) using `sounddevice` and `NumPy`.
- Recorded spoken commands after double-clapping, saved temporary `.wav` audio, transcribed via `openai-whisper`, and populated the **Project / Feature Request** input box via `UltronDesktopUI.set_request_text`.

## 2. Auto-Run After Whisper Voice Prompt (`triggers/tray_ui.py`)
- Added an optional **Auto-run after voice** checkbox (`BooleanVar` + `tk.Checkbutton`) so non-empty Whisper transcripts automatically launch the Ultron pipeline when checked.

## 3. J.A.R.V.I.S.-Inspired Upgrades & Phase 4 (Voice TTS + Screen Vision)
- Added `core/persona.py` (`ULTRON_JARVIS_PERSONA`).
- Added `voice/tts_engine.py` (`UltronVoiceEngine`) supporting non-blocking queued speech, barge-in `interrupt()`, cloud TTS (`OpenAI` audio API), and local fallback (`pyttsx3`).
- Added `tools/screen_vision.py` (`capture_monitor_png_bytes`, `analyze_screen`) using `mss` + `Pillow` and vision models (`qwen2.5vl:7b` via Ollama or cloud vision).

## 4. Phase 5: Persistent SQLite + Embedding Memory (`memory/store.py`)
- Added `UltronMemoryStore` with SQLite storage and Ollama embedding vector recall (`nomic-embed-text`) with cosine similarity ranking and lexical fallback across `workspace`, `tech_stack`, and `security_pattern`.
- Added `add_memory`, `update_memory`, `delete_memory`, `list_memories`, `recall`, `format_context_for_prompt`, `record_mission_outcome`, `export_memories_json`, and `import_memories_json`.

## 5. UI Actions for Preferences, Memory Viewer, Search, Backup & Custom Presets
- Added **Remember Stack Preference** dialog with built-in templates, **Apply Preset**, **Save as Custom Preset** (`presets/custom_presets.json`), **Delete Custom Preset**, and **Clear Form**.
- Added **View Stored Memories** window with category filter radio buttons, real-time keyword/tag search + **Clear**, **Edit Selected**, **Delete Selected**, **Export JSON**, and **Import JSON**.
