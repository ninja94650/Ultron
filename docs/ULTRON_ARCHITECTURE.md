# ULTRON Architecture (As Implemented)

- **`main.py`**: Entry point, CLI flags (`--diagnostics`, `--no-voice`, `--no-sentinel`, `--no-greeting`), and wiring of core services, UI, and voice listener.
- **`core/config.py`**: `.env` loader (`load_dotenv`), `env_bool`, and `ULTRON_DATA_DIR` resolution (`data_dir`, `data_path`).
- **`core/intents.py` & `core/timeparse.py`**: Offline deterministic intent router (`route_intent`) and natural-language time/reminder parser.
- **`core/chat_llm.py`**: Lightweight chat client for `UltronAssistant` (Ollama-first, OpenAI-compatible cloud fallback, 30s circuit breaker).
- **`core/assistant.py`**: Main utterance pipeline (`UltronAssistant`): pending confirmations → offline `route_intent` → `ChatLLM` tool loop (max 4 steps) → fallback. Enforces confirmation on `risky` tools and after `untrusted` tool output.
- **`core/model_router.py`**: 4-level adaptive `ModelRouter` (`DETERMINISTIC`, `LIGHTWEIGHT`, `REASONING`, `SPECIALIST`) with capability detection, context trimming, session reuse, and `TTLCache`.
- **`core/resource_manager.py`**: `ResourceManager` & `TTLCache` for CPU/RAM/disk snapshots, bounded concurrency, idle model unloading, and low-memory degradation.
- **`core/task_scheduler.py`**: `TaskScheduler` with priority heap, `depends_on` DAG ordering, `idempotency_key` deduplication, cancellation, and SQLite checkpoints.
- **`core/orchestrator.py`**: `build_ultron_graph` multi-agent mission pipeline (Scout → Architect → Developer → Security → Test Runner → Delivery) with bounded security and test-remediation loops.
- **`core/scheduler.py` & `core/sentinel.py`**: Persistent SQLite `ReminderScheduler` and background `Sentinel` system/port monitor.
- **`memory/store.py`**: SQLite `UltronMemoryStore` with Ollama embeddings, lexical fallback, deduplication, and JSON export/import.
- **`tools/`**: `system_tools.py` (`ToolRegistry`), `screen_vision.py`, `skills_manager.py`, `workspace_writer.py`, `web_learning.py` (SSRF-guarded URL extraction), and `dev_tools.py` (workspace code search, bounded file read, `unittest` runner, `git_status`), plus `youtube_learning.py` (caption-only YouTube learning with optional `yt-dlp`).
- **`triggers/` & `voice/`**: `clap_listener.py`, `tray_ui.py`, `hud.py`, optional paired `holo_web.py` browser dashboard, and `tts_engine.py`.


- **Optional paired hologram dashboard:** disabled by default; authenticated telemetry and allow-listed remote voice-stop/privacy controls. LAN binding requires a second explicit opt-in and should be used only on trusted networks.
- **YouTube learning:** optional `yt-dlp` caption extraction; no video/audio download, source attribution retained, and transcript text treated as untrusted.
