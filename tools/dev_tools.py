"""Safe programming and day-to-day workspace tools for ULTRON."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from core.config import PROJECT_ROOT

_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".pytest_cache"}


def _safe_resolve(rel_path: str, root: Path | None = None) -> Path:
    base = (root or PROJECT_ROOT).resolve()
    target = (base / rel_path).resolve()
    if base != target and base not in target.parents:
        raise ValueError(f"Path outside workspace: {rel_path}")
    return target


def search_code(query: str, rel_dir: str = "", root: Path | None = None, max_hits: int = 20) -> str:
    """Search for a text/symbol pattern in workspace source files."""
    needle = query.strip()
    if not needle:
        return "Provide a non-empty search query."
    base = _safe_resolve(rel_dir, root=root) if rel_dir.strip() else (root or PROJECT_ROOT).resolve()
    if not base.exists():
        return f"Directory not found: {rel_dir}"

    hits: list[str] = []
    for path in base.rglob("*"):
        if any(part in _SKIP_DIRS for part in path.parts):
            continue
        if not path.is_file() or path.stat().st_size > 256_000:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for idx, line in enumerate(text.splitlines(), 1):
            if needle.lower() in line.lower():
                rel = path.relative_to((root or PROJECT_ROOT).resolve())
                hits.append(f"{rel}:{idx}: {line.strip()[:120]}")
                if len(hits) >= max_hits:
                    return "\n".join(hits)
    return "\n".join(hits) if hits else f"No matches for '{needle}'."


def read_project_file(rel_path: str, start_line: int = 1, end_line: int = 120, root: Path | None = None) -> str:
    """Read a bounded line range from a workspace file."""
    target = _safe_resolve(rel_path, root=root)
    if not target.is_file():
        return f"File not found: {rel_path}"
    lines = target.read_text(encoding="utf-8", errors="ignore").splitlines()
    start = max(1, int(start_line))
    end = min(len(lines), max(start, int(end_line)))
    numbered = [f"{i}: {lines[i - 1]}" for i in range(start, end + 1)]
    return "\n".join(numbered) or "(empty file)"


def run_project_tests(test_target: str = "", root: Path | None = None) -> str:
    """Run Python unittest discovery (or a specific test module) safely."""
    base = (root or PROJECT_ROOT).resolve()
    cmd = [sys.executable, "-m", "unittest"]
    cleaned = test_target.strip()
    if cleaned:
        if any(ch in cleaned for ch in (";", "&", "|", "`", "$", ">", "<")):
            raise ValueError("Invalid characters in test target.")
        cmd.extend([cleaned, "-v"])
    else:
        cmd.extend(["discover", "-s", "tests", "-t", ".", "-v"])
    proc = subprocess.run(cmd, cwd=str(base), capture_output=True, text=True, timeout=60)
    status = "PASSED" if proc.returncode == 0 else f"FAILED (exit {proc.returncode})"
    tail = (proc.stdout + "\n" + proc.stderr).strip()[-1000:]
    return f"Tests {status}:\n{tail}"


def git_status(root: Path | None = None) -> str:
    """Return concise git branch and status, or a clear note if not a git repo."""
    base = (root or PROJECT_ROOT).resolve()
    if not (base / ".git").exists():
        return "Not a git repository."
    proc = subprocess.run(["git", "status", "-sb"], cwd=str(base), capture_output=True, text=True, timeout=10)
    return (proc.stdout or proc.stderr).strip() or "Clean working tree."
