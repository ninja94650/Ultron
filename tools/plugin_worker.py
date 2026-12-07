"""Untrusted WASI plugin runner. Invoked only as a short-lived child process.

The module receives one bounded JSON argument through WASI argv and must write one JSON response to stdout.
No directories are preopened and only WASI Preview 1 imports are linked.
"""
from __future__ import annotations

import errno
import json
import os
import sys
from pathlib import Path

try:
    import resource
except ImportError:  # Windows has no resource module; Wasmtime limits and parent timeout still apply.
    resource = None


def main() -> int:
    if len(sys.argv) != 7:
        return 64
    module_path, input_path, output_path, error_path = map(Path, sys.argv[1:5])
    fuel_limit = int(sys.argv[5])
    memory_limit = int(sys.argv[6])
    if memory_limit < 1 or memory_limit > 64 * 1024 * 1024:
        return 64
    stdout_buffer = bytearray()
    stderr_buffer = bytearray()
    try:
        input_bytes = input_path.read_bytes()
        if len(input_bytes) > 16 * 1024:
            raise ValueError("Plugin input exceeds 16 KB.")
        input_text = input_bytes.decode("utf-8")
        if not isinstance(json.loads(input_text), dict):
            raise ValueError("Plugin input must be a JSON object.")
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
        wasi.argv = ["ultron-plugin", input_text]
        def capture_stdout(chunk: bytes) -> int:
            if len(stdout_buffer) + len(chunk) > 16 * 1024:
                return -errno.EFBIG
            stdout_buffer.extend(chunk)
            return len(chunk)

        def capture_stderr(chunk: bytes) -> int:
            if len(stderr_buffer) + len(chunk) > 4 * 1024:
                return -errno.EFBIG
            stderr_buffer.extend(chunk)
            return len(chunk)

        if os.name == "nt":
            # Wasmtime's Python custom-output callback crashes on some Windows hosts;
            # use native file-backed stdout there and enforce the response cap in the parent.
            wasi.stdout_file = str(output_path)
            wasi.stderr_file = os.devnull
        else:
            wasi.stdout_custom = capture_stdout
            wasi.stderr_custom = capture_stderr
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
        if os.name != "nt":
            output_path.write_bytes(stdout_buffer)
            error_path.write_bytes(stderr_buffer[:2000])
        return 0
    except Exception as exc:
        try:
            detail = bytes(stderr_buffer[:1200]) + f"\n{type(exc).__name__}: {exc}".encode("utf-8", errors="replace")
            error_path.write_bytes(detail[:2000])
        except OSError:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
