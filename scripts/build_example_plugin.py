"""Build the stateless WASI JSON echo plugin used by ULTRON's quick-start guide."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import wasmtime


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "examples" / "plugins" / "echo.wat"
PLUGIN_DIR = ROOT / "plugins" / "echo"


def main() -> int:
    module = bytes(wasmtime.wat2wasm(SOURCE.read_text(encoding="utf-8")))
    PLUGIN_DIR.mkdir(parents=True, exist_ok=True)
    (PLUGIN_DIR / "plugin.wasm").write_bytes(module)
    manifest = {
        "schema_version": 1,
        "plugin_id": "echo",
        "name": "JSON Echo",
        "version": "1.0.0",
        "description": "Echoes one JSON request through WASI stdin/stdout.",
        "permissions": ["compute"],
        "module": "plugin.wasm",
        "module_sha256": hashlib.sha256(module).hexdigest(),
    }
    (PLUGIN_DIR / "plugin.json").write_text(
        json.dumps(manifest, ensure_ascii=True, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Built {PLUGIN_DIR / 'plugin.wasm'}")
    print("Manifest fingerprint will be calculated by ULTRON on discovery.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
