"""Untrusted WASI plugin runner. Invoked only as a short-lived child process.

The module receives one JSON request on stdin and must write one JSON response to stdout.
No directories are preopened and only WASI Preview 1 imports are linked.
"""
from __future__ import annotations

import json
import sys

try:
    import resource
except ImportError:  # Windows has no resource module; Wasmtime limits and parent timeout still apply.
    resource = None
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 7:
        return 64
    module_path, input_path, output_path, error_path = map(Path, sys.argv[1:5])
    fuel_limit = int(sys.argv[5])
    memory_limit = int(sys.argv[6])
    if memory_limit < 1 or memory_limit > 64 * 1024 * 1024:
        return 64
    try:
        if resource is not None:
            resource.setrlimit(resource.RLIMIT_FSIZE, (32 * 1024, 32 * 1024))
            resource.setrlimit(resource.RLIMIT_CPU, (10, 11))

        import wasmtime

        config = wasmtime.Config()
        config.consume_fuel = True
        engine = wasmtime.Engine(config)
        module = wasmtime.Module.from_file(engine, str(module_path))
        store = wasmtime.Store(engine)
        store.set_fuel(fuel_limit)
        store.set_limits(
            memory_size=memory_limit,
            table_elements=10_000,
            instances=8,
            tables=8,
            memories=4,
        )
        wasi = wasmtime.WasiConfig()
        wasi.argv = ["ultron-plugin"]
        wasi.stdin_file = str(input_path)
        wasi.stdout_file = str(output_path)
        wasi.stderr_file = str(error_path)
        store.set_wasi(wasi)
        linker = wasmtime.Linker(engine)
        linker.define_wasi()
        instance = linker.instantiate(store, module)
        exports = instance.exports(store)
        try:
            start = exports["_start"]
        except KeyError as exc:
            raise RuntimeError("WASI plugin must export the command entrypoint _start.") from exc
        start(store)
        return 0
    except Exception as exc:
        try:
            error_path.write_text(f"{type(exc).__name__}: {exc}"[:2000], encoding="utf-8")
        except OSError:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
