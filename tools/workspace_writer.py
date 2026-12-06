"""Safe workspace writer for ULTRON mission outputs."""

from __future__ import annotations

import os
import re
from pathlib import Path

from core.config import data_dir


def _slugify(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip().lower()).strip("-")
    return cleaned[:48] or "mission"


class WorkspaceWriter:
    """Creates isolated project directories and writes files safely (no path traversal)."""

    def __init__(self, base_path: str | Path | None = None) -> None:
        raw = base_path or os.getenv("ULTRON_WORKSPACES_DIR", "").strip()
        self.base_path = Path(raw).expanduser().resolve() if raw else (data_dir() / "workspaces").resolve()
        self.base_path.mkdir(parents=True, exist_ok=True)

    def create_project_dir(self, request: str) -> Path:
        slug = _slugify(" ".join(request.split()[:5]))
        candidate = self.base_path / slug
        idx = 2
        while candidate.exists():
            candidate = self.base_path / f"{slug}-{idx}"
            idx += 1
        candidate.mkdir(parents=True, exist_ok=True)
        return candidate

    def write_file(self, project_dir: str | Path, rel_path: str, content: str) -> Path:
        root = Path(project_dir).resolve()
        target = (root / rel_path).resolve()
        if root != target and root not in target.parents:
            raise ValueError(f"Unsafe path outside project workspace: {rel_path}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target
