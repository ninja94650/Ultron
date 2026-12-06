# ULTRON Performance Report

## Environment & Hardware Limitations
- **OS:** Windows (Python 3.14.2)
- **Installed core packages:** `numpy 2.5.3`, `pyttsx3 2.99`, `sounddevice 0.5.6`, `pytest 9.1.1`
- **Optional packages not yet installed in system Python:** `Pillow`, `psutil`, `ollama`, `openai`, `langgraph`, `mss`, `pystray` (causing 7 pre-existing `PIL`-dependent tests in `test_audio_vision.py`, `test_main_wiring.py`, and `test_ui_smoke.py` to error until `pip install -r requirements.txt` is run).

## Measured Baselines (Post-Integration)
Measured via `tracemalloc` and `time.perf_counter()` on cold module import and core operations:

| Metric | Measured Value | Notes |
|---|---|---|
| Cold core module import (`intents`, `model_router`, `resource_manager`, `task_scheduler`, `orchestrator`, `memory.store`, `web_learning`) | **837.92 ms** | Includes SQLite & stdlib initialization |
| Peak traced Python memory during core init | **12.42 MB** | Lightweight stdlib-first footprint |
| `ModelRouter.select()` (Level 1 deterministic) | **0.037 ms** | Zero network or model-load overhead |
| `route_intent()` offline intent classification | **3.060 ms** | Regex/keyword deterministic router |
| `UltronMemoryStore.recall()` (SQLite lexical) | **7.003 ms** | Local SQLite FTS/LIKE fallback |

## Implemented Optimizations
1. **4-Level Adaptive Model Routing (`core/model_router.py`):** Routes deterministic queries to Level 1 (`0.037 ms`) without touching Ollama or cloud APIs.
2. **Lazy Session Loading & Idle Unloading (`core/resource_manager.py`):** LLM clients are instantiated on first use and evicted after `ULTRON_MODEL_IDLE_SEC` (default `300s`).
3. **Bounded TTL Response Caching (`TTLCache`):** Eliminates duplicate LLM completions and repeated web fetches (`tools/web_learning.py`).
4. **Concurrent DAG Task Scheduling (`core/task_scheduler.py`):** Runs independent tasks concurrently within `ULTRON_MAX_CONCURRENT_TASKS` while preserving dependency order and idempotency.
