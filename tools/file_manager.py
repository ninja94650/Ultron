"""Natural-language file management tools for ULTRON (find, open, rename, organize)."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path

from core.config import PROJECT_ROOT

_SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__"}
_CATEGORIES = {
    "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp"},
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".md", ".csv", ".xlsx", ".pptx"},
    "Code": {".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".json", ".yaml", ".yml"},
    "Archives": {".zip", ".tar", ".gz", ".7z", ".rar"},
    "Media": {".mp3", ".wav", ".mp4", ".mov", ".mkv", ".avi"},
}


def _resolve_safe_base(raw_dir: str = "") -> Path:
    if not raw_dir.strip():
        return PROJECT_ROOT.resolve()
    p = Path(raw_dir).expanduser().resolve()
    allowed_roots = [PROJECT_ROOT.resolve(), Path.home().resolve()]
    if not any(p == r or r in p.parents for r in allowed_roots):
        raise ValueError(f"Path outside allowed user/workspace roots: {p}")
    return p


def find_files(pattern: str, root_dir: str = "", limit: int = 25) -> str:
    """Find files matching ``pattern`` (substring or glob) within workspace or home."""
    needle = pattern.strip().lower()
    if not needle:
        return "Provide a filename or pattern to search for."
    base = _resolve_safe_base(root_dir)
    if not base.exists():
        return f"Directory not found: {base}"

    matches: list[str] = []
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d not in _SKIP and not d.startswith(".")]
        for fname in files:
            if needle in fname.lower() or Path(fname).match(pattern.strip()):
                matches.append(str(Path(root) / fname))
                if len(matches) >= limit:
                    return "\n".join(matches)
    return "\n".join(matches) if matches else f"No files matching '{pattern}' found in {base}."


def open_local_file(file_path: str) -> str:
    """Open an existing local file with the OS default application."""
    target = _resolve_safe_base(file_path)
    if not target.is_file():
        return f"File not found: {file_path}"
    system = platform.system()
    if system == "Windows":
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif system == "Darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])
    return f"Opened {target.name}."


def rename_file(src_path: str, new_name: str) -> str:
    """Rename a file within the same directory (blocks directory traversal)."""
    clean_name = Path(new_name.strip()).name
    if not clean_name or clean_name in (".", "..") or "/" in new_name or "\\" in new_name:
        raise ValueError("new_name must be a plain filename without path separators.")
    src = _resolve_safe_base(src_path)
    if not src.is_file():
        return f"File not found: {src_path}"
    dst = src.with_name(clean_name)
    if dst.exists():
        return f"Target already exists: {dst.name}"
    src.rename(dst)
    return f"Renamed {src.name} to {dst.name}."


def organize_folder(folder_path: str, dry_run: bool = True) -> str:
    """Categorize loose files in ``folder_path`` into Images/Documents/Code/Archives/Media/Other."""
    base = _resolve_safe_base(folder_path)
    if not base.is_dir():
        return f"Folder not found: {folder_path}"

    plan: dict[str, list[str]] = {}
    for item in sorted(base.iterdir()):
        if not item.is_file() or item.name.startswith("."):
            continue
        ext = item.suffix.lower()
        cat = next((k for k, exts in _CATEGORIES.items() if ext in exts), "Other")
        plan.setdefault(cat, []).append(item.name)
        if not dry_run:
            dest_dir = base / cat
            dest_dir.mkdir(exist_ok=True)
            shutil.move(str(item), str(dest_dir / item.name))

    if not plan:
        return f"No loose files to organize in {base.name}."
    summary = ", ".join(f"{cat}: {len(names)}" for cat, names in sorted(plan.items()))
    prefix = "Dry-run organization plan" if dry_run else "Organized files"
    return f"{prefix} for {base.name}: {summary}."
