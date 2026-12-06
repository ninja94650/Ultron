# ULTRON Baseline Test Report (Milestone 1)

## Environment
- **OS:** Windows
- **Python:** `3.14.2` (`.venv\Scripts\python.exe`)
- **Dependencies:** Installed from `requirements.txt` and `requirements-dev.txt`

## Baseline Test Run
- **Command:** `.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v`
- **Result:** `Ran 66 tests in 85.962s` — **65 passed, 1 failed, 0 errors**

### Failure Details
```text
======================================================================
FAIL: test_voice_mission_needs_confirmation_then_runs_and_announces (tests.test_main_wiring.MainWiring.test_voice_mission_needs_confirmation_then_runs_and_announces)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\Users\Dell\OneDrive\Pictures\Desktop\Ultron\tests\test_main_wiring.py", line 108, in test_voice_mission_needs_confirmation_then_runs_and_announces
    self.assertEqual(GRAPH_STATES[-1]["request"], "build me a booking app with login")
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 'create a REST api for invoices' != 'build me a booking app with login'
- create a REST api for invoices
+ build me a booking app with login
```

## Diagnostics Run
- **Command:** `.\.venv\Scripts\python.exe main.py --diagnostics`
- **Exit Code:** `0`
- **Summary:** 10/12 modules `[ OK ]` (`ollama`, `openai`, `mss`, `PIL`, `pystray`, `tkinter`, `psutil`, `pyttsx3`, `langgraph`, `numpy`); `sounddevice` and `whisper` `[MISS]` (optional `requirements-voice.txt` extras). Ollama not reachable (`ConnectionError`).

## Lint Run
- **Command:** `.\.venv\Scripts\ruff.exe check .`
- **Exit Code:** `1`
- **Error:** `Unknown rule selector 'E704' in 'ignore' from pyproject.toml` (ruff `0.17.6`).
