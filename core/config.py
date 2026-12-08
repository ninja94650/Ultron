"""Configuration helpers: ``.env`` loading and the on-disk data directory.

Precedence: real environment variables > ``.env`` file > built-in defaults.
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path | None = None) -> int:
    """Load ``KEY=VALUE`` lines from a local env file. Never overrides existing variables.

    Supports ``#`` comments (full-line and trailing), optional ``export`` prefixes and quoted values.
    Returns the number of variables loaded.
    """
    configured = os.getenv("ULTRON_ENV_FILE", "").strip()
    private_env = Path.home() / ".ultron.env"
    default_env = private_env if private_env.is_file() else PROJECT_ROOT / ".env"
    env_path = path or (Path(configured).expanduser() if configured else default_env)
    if not env_path.is_file():
        return 0

    loaded = 0
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].strip()
        if key and key not in os.environ:
            os.environ[key] = value
            loaded += 1
    return loaded


def env_bool(name: str, default: bool) -> bool:
    return os.getenv(name, "true" if default else "false").strip().lower() in ("1", "true", "yes", "on")


def data_dir() -> Path:
    """Directory for databases and runtime state (``ULTRON_DATA_DIR`` or ~/.ultron/data)."""
    raw = os.getenv("ULTRON_DATA_DIR", "").strip()
    path = Path(raw).expanduser() if raw else Path.home() / ".ultron" / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def data_path(filename: str) -> str:
    return str(data_dir() / filename)
