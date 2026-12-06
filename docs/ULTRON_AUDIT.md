# ULTRON Audit (Milestone 1)

## Findings

### 1. [High] `test_main_wiring.py` race / ordering failure
- **Evidence:** `test_voice_mission_needs_confirmation_then_runs_and_announces` failed with `AssertionError: 'create a REST api for invoices' != 'build me a booking app with login'` at `tests/test_main_wiring.py:108`.
- **Affected files:** `tests/test_main_wiring.py`
- **Root cause:** `test_autorun_skips_voice_confirmation` runs before `test_voice_mission_needs_confirmation_then_runs_and_announces` and both share `GRAPH_STATES` without waiting for `test_autorun_skips_voice_confirmation`'s background thread/mission to settle, or `GRAPH_STATES[-1]` is read after a concurrent append.
- **Recommended fix:** Ensure `GRAPH_STATES` is checked for the expected request or wait for the mission thread to complete cleanly.

### 2. [Medium] `pyproject.toml` ruff rule `E704` rejected by `ruff 0.17.6`
- **Evidence:** `.\.venv\Scripts\ruff.exe check .` exited with code 1: `Unknown rule selector 'E704' in 'ignore' from pyproject.toml`.
- **Affected files:** `pyproject.toml` (line 30)
- **Root cause:** `E704` was removed/unsupported in newer `ruff` releases.
- **Recommended fix:** Remove `E704` from `[tool.ruff.lint].ignore` in `pyproject.toml`.

### 3. [Medium] 29 environment variables used in code are missing from `.env.example`
- **Evidence:** `Select-String` across `main.py`, `core/*.py`, `tools/*.py`, `memory/*.py`, `triggers/*.py`, `voice/*.py` found 29 env vars not present in `.env.example` (including `ULTRON_DATA_DIR`, `ULTRON_MEMORY_DB`, `ULTRON_ASSISTANT_DB`, `ULTRON_TASKS_DB`, `ULTRON_WORKSPACES_DIR`, `ULTRON_MAX_CONCURRENT_TASKS`, `ULTRON_MAX_CONCURRENT_MODELS`, `ULTRON_MODEL_IDLE_SEC`, `ULTRON_CONTEXT_WINDOW`, `ULTRON_CACHE_MAX_ENTRIES`, `ULTRON_CACHE_TTL_SEC`, `OLLAMA_FAST_MODEL`, `OLLAMA_REASONING_MODEL`, `OLLAMA_CODE_MODEL`, `CLOUD_FAST_MODEL`, `CLOUD_REASONING_MODEL`, `VOICE_ENABLED`, etc.).
- **Affected files:** `.env.example`
- **Root cause:** New configuration keys were added in code without updating `.env.example`.
- **Recommended fix:** Document all active environment variables in `.env.example` with comments.

### 4. [Medium] `.ai-studio/` not listed in root `.gitignore`
- **Evidence:** `Select-String -Path ".gitignore" -Pattern "\.env|\.ai-studio|data/"` matched `.env` (line 11) and `data/` (line 12), but not `.ai-studio/`.
- **Affected files:** `.gitignore`
- **Root cause:** `.ai-studio/` was created by the toolkit installer without adding `.ai-studio/` to root `.gitignore`.
- **Recommended fix:** Add `.ai-studio/` (or `.ai-studio/learned/` and ephemeral files) to `.gitignore`.

### 5. [Low] `RESOURCE_BUDGET.md` hard-codes `data/ultron_tasks.sqlite3`
- **Evidence:** `RESOURCE_BUDGET.md` states `data/ultron_tasks.sqlite3`, whereas `core/task_scheduler.py:49` uses `data_path("ultron_tasks.sqlite3")` (which respects `ULTRON_DATA_DIR`).
- **Affected files:** `RESOURCE_BUDGET.md`
- **Recommended fix:** Update `RESOURCE_BUDGET.md` to reference `ULTRON_DATA_DIR` / `data_path("ultron_tasks.sqlite3")`.

### 6. [Info] Repository is not a Git repository
- **Evidence:** `git status` returned `fatal: not a git repository (or any of the parent directories): .git`.
- **Affected files:** Workspace root
- **Note:** `git check-ignore -v .env` could not be run without `.git`.

### 7. [Info] `AGENTS.md` and `CLAUDE.md` parity
- **Evidence:** `(Get-FileHash AGENTS.md).Hash -eq (Get-FileHash CLAUDE.md).Hash` returned `True` (identical).

### 8. [Info] `TOKEN_EFFICIENCY_REPORT.md` & `PERFORMANCE_REPORT.md` claims
- **Evidence:** Baseline timings in `PERFORMANCE_REPORT.md` (`837.92 ms` cold import, `12.42 MB` peak memory, `0.037 ms` `ModelRouter.select`, `3.060 ms` `route_intent`, `7.003 ms` `UltronMemoryStore.recall`) were directly measured.
- **UNVERIFIED:** `TOKEN_EFFICIENCY_REPORT.md` lists `42/42` tests from an earlier subset run; full discovery in `.venv` ran `66` tests with `65` passed and `1` failed.
