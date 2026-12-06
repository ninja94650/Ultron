"""Skills discovery and token-budgeted context loader for ULTRON."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.config import PROJECT_ROOT


class SkillsManager:
    """Discovers toolkit & project skills and formats compact prompt context."""

    def __init__(self, skills_dir: str | Path = "skills") -> None:
        raw = Path(skills_dir)
        self.primary_dir = raw if raw.is_absolute() else (PROJECT_ROOT / raw)
        self._cached_skills: list[dict[str, str]] = []
        self._last_sync: str = ""

    def _skill_roots(self) -> list[Path]:
        roots = [
            self.primary_dir,
            PROJECT_ROOT / ".claude" / "skills",
            PROJECT_ROOT / ".agents" / "skills",
            Path.home() / ".gemini" / "config" / "skills",
        ]
        extra = os.getenv("ULTRON_EXTRA_SKILLS_DIR", "").strip()
        if extra:
            roots.append(Path(extra).expanduser())
        return [r for r in roots if r.exists() and r.is_dir()]

    def sync_skills(self) -> dict[str, Any]:
        """Scan local skill roots without unnecessary network calls."""
        found: dict[str, dict[str, str]] = {}
        for root in self._skill_roots():
            for entry in sorted(root.iterdir()):
                if not entry.is_dir():
                    continue
                skill_md = entry / "SKILL.md"
                if not skill_md.is_file():
                    continue
                if entry.name in found:
                    continue
                summary = self._extract_description(skill_md)
                found[entry.name] = {"name": entry.name, "path": str(skill_md), "description": summary}

        self._cached_skills = list(found.values())
        self._last_sync = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return {
            "git_sync": "local",
            "skills_count": len(self._cached_skills),
            "updated_at": self._last_sync,
        }

    @staticmethod
    def _extract_description(skill_md: Path) -> str:
        try:
            lines = skill_md.read_text(encoding="utf-8", errors="ignore").splitlines()[:20]
        except Exception:
            return ""
        for line in lines:
            stripped = line.strip()
            if stripped.lower().startswith("description:"):
                return stripped.split(":", 1)[1].strip().strip("\"'")[:160]
        for line in lines:
            stripped = line.strip()
            if stripped and not stripped.startswith("---") and not stripped.startswith("#"):
                return stripped[:160]
        return ""

    def list_skills(self) -> list[dict[str, str]]:
        if not self._cached_skills:
            self.sync_skills()
        return list(self._cached_skills)

    def load_skills_context(self, max_chars: int = 2400) -> str:
        """Return a token-budgeted list of available skills."""
        skills = self.list_skills()
        if not skills:
            return ""
        lines: list[str] = []
        used = 0
        for item in skills:
            line = f"- {item['name']}: {item['description']}" if item["description"] else f"- {item['name']}"
            if used + len(line) + 1 > max_chars:
                break
            lines.append(line)
            used += len(line) + 1
        return "\n".join(lines)
