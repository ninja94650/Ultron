# ULTRON Resource Budget

## Configurable Limits (Environment Variables)
| Variable | Default | Purpose |
|---|---|---|
| `ULTRON_MAX_CONCURRENT_TASKS` | `4` | Maximum concurrent background/scheduled tasks |
| `ULTRON_MAX_CONCURRENT_MODELS` | `1` | Maximum simultaneously active model sessions |
| `ULTRON_MODEL_IDLE_SEC` | `300` | Idle seconds before unloading cached model sessions |
| `ULTRON_CACHE_MAX_ENTRIES` | `256` | Bounded LRU+TTL cache capacity |
| `ULTRON_CACHE_TTL_SEC` | `300` | Default cache entry lifetime in seconds |
| `ULTRON_CONTEXT_WINDOW` | `8192` | Token budget cap for model prompts |
| `ULTRON_MODEL_TIMEOUT_SEC` | `60` | Per-request inference timeout |
| `MAX_SECURITY_LOOPS` | `2` | Maximum developer-security remediation cycles per mission |

## Low-Memory Degradation Policy (`core/resource_manager.py`)
- When RAM utilization reaches `>= 85%` or available RAM drops below `1024 MB`:
  1. `effective_concurrency()` drops to `1`.
  2. `degrade_if_needed()` unloads idle model sessions and clears `TTLCache`.
  3. `ModelRouter.select()` downgrades `REASONING` requests to `LIGHTWEIGHT`.

## Bounded Storage & Retention
- Web learning artifacts are stored per-project in `.ai-studio/learned/` (never globally across repos).
- `TaskScheduler` checkpoints persist in `ULTRON_DATA_DIR` (`data_path("ultron_tasks.sqlite3")`) with bounded queue size (`128`).
- `ResourceManager` latency histograms retain only the latest `100` samples per metric.
