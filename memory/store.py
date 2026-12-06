"""ULTRON persistent memory: SQLite + Ollama embeddings with lexical fallback.

Upgrades over v1
----------------
* Connections are always closed (``sqlite3``'s context manager only commits).
* Content-hash de-duplication on add/import (re-importing a backup no longer
  doubles every entry; repeated missions don't spam identical rows).
* New ``user_fact`` kind for things the user tells the assistant
  ("remember that my college project demo is on Friday").
* Conversation log (``conversation_turns``) so the assistant keeps short-term
  continuity across restarts.
* Ollama failures trigger a back-off window so the UI never stalls on a dead
  embedding server; recall silently degrades to lexical scoring.
* Query-embedding LRU cache and a small recency bonus in ``recall``.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Literal

import numpy as np

from core.config import data_path

try:
    from ollama import Client as OllamaClient
except ImportError:  # pragma: no cover - optional at import time
    OllamaClient = None  # type: ignore[assignment]

MemoryKind = Literal["workspace", "tech_stack", "security_pattern", "user_fact"]
VALID_KINDS: tuple[str, ...] = ("workspace", "tech_stack", "security_pattern", "user_fact")

_MEMORY_COLUMNS = (
    "id, kind, title, content, project_dir, tags_json, created_at"
)


def _normalize_tags(tags: list[str] | None) -> list[str]:
    seen: list[str] = []
    for tag in tags or []:
        cleaned = str(tag).strip().lower()
        if cleaned and cleaned not in seen:
            seen.append(cleaned)
    return seen[:15]


def _content_hash(kind: str, title: str, content: str) -> str:
    norm = f"{kind}|{' '.join(title.lower().split())}|{' '.join(content.lower().split())}"
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()


class UltronMemoryStore:
    def __init__(self, db_path: str | None = None) -> None:
        raw_path = db_path or os.getenv("ULTRON_MEMORY_DB") or data_path("ultron_memory.sqlite3")
        self.db_path = Path(raw_path).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self.ollama_host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
        self.embed_model = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text").strip()
        self._embed_timeout = float(os.getenv("OLLAMA_EMBED_TIMEOUT_SEC", "8"))
        self._ollama = (
            OllamaClient(host=self.ollama_host, timeout=self._embed_timeout)
            if OllamaClient is not None
            else None
        )
        self._embed_backoff_until = 0.0
        self._query_cache: OrderedDict[str, np.ndarray | None] = OrderedDict()
        self._lock = threading.RLock()

        self._init_db()

    # ------------------------------------------------------------------ DB --
    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self._conn() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    project_dir TEXT DEFAULT '',
                    tags_json TEXT DEFAULT '[]',
                    embedding_blob BLOB,
                    embedding_dim INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(memories)").fetchall()}
            if "content_hash" not in cols:
                conn.execute("ALTER TABLE memories ADD COLUMN content_hash TEXT DEFAULT ''")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memories_kind ON memories(kind)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memories_created ON memories(created_at DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memories_hash ON memories(content_hash)")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS conversation_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    text TEXT NOT NULL,
                    source TEXT DEFAULT 'text',
                    created_at TEXT NOT NULL
                )
                """
            )
            # Back-fill hashes for rows created by v1 so de-dup works on old data.
            legacy = conn.execute(
                "SELECT id, kind, title, content FROM memories WHERE content_hash IS NULL OR content_hash = ''"
            ).fetchall()
            for row in legacy:
                conn.execute(
                    "UPDATE memories SET content_hash = ? WHERE id = ?",
                    (_content_hash(row["kind"], row["title"], row["content"]), row["id"]),
                )

    # ---------------------------------------------------------- embeddings --
    def _embed_text(self, text: str) -> np.ndarray | None:
        cleaned = " ".join(text.split()).strip()[:4000]
        if not cleaned or self._ollama is None:
            return None
        if time.monotonic() < self._embed_backoff_until:
            return None
        try:
            resp = self._ollama.embed(model=self.embed_model, input=cleaned)
            vectors = getattr(resp, "embeddings", None)
            if not vectors and isinstance(resp, dict):
                vectors = resp.get("embeddings")
            if not vectors or not vectors[0]:
                return None
            vec = np.asarray(vectors[0], dtype=np.float32)
            norm = float(np.linalg.norm(vec))
            if norm == 0.0:
                return None
            return vec / norm
        except Exception:
            # Ollama is down / model missing: stop hammering it for a minute.
            self._embed_backoff_until = time.monotonic() + 60.0
            return None

    def _embed_query_cached(self, query: str) -> np.ndarray | None:
        key = " ".join(query.lower().split())[:500]
        if key in self._query_cache:
            self._query_cache.move_to_end(key)
            return self._query_cache[key]
        vec = self._embed_text(query)
        if vec is not None:  # never cache failures
            self._query_cache[key] = vec
            while len(self._query_cache) > 64:
                self._query_cache.popitem(last=False)
        return vec

    @staticmethod
    def _vec_to_blob(vec: np.ndarray | None) -> tuple[bytes | None, int]:
        if vec is None:
            return None, 0
        return vec.astype(np.float32).tobytes(), int(vec.shape[0])

    @staticmethod
    def _blob_to_vec(blob: bytes | None, dim: int) -> np.ndarray | None:
        if not blob or dim <= 0:
            return None
        vec = np.frombuffer(blob, dtype=np.float32)
        if vec.shape[0] != dim:
            return None
        norm = float(np.linalg.norm(vec))
        return vec / norm if norm > 0.0 else None

    @staticmethod
    def _lexical_score(query: str, title: str, content: str, tags: list[str]) -> float:
        q_tokens = {w.lower().strip(".,!?;:'\"") for w in query.split() if len(w) > 2}
        q_tokens.discard("")
        if not q_tokens:
            return 0.0
        haystack = f"{title} {content} {' '.join(tags)}".lower()
        hits = sum(1 for tok in q_tokens if tok in haystack)
        return hits / float(len(q_tokens))

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "kind": row["kind"],
            "title": row["title"],
            "content": row["content"],
            "project_dir": row["project_dir"],
            "tags": json.loads(row["tags_json"] or "[]"),
            "created_at": row["created_at"],
        }

    # ---------------------------------------------------------------- CRUD --
    def add_memory(
        self,
        kind: MemoryKind,
        title: str,
        content: str,
        project_dir: str = "",
        tags: list[str] | None = None,
    ) -> int:
        if kind not in VALID_KINDS:
            raise ValueError(f"Unknown memory kind: {kind!r}")
        clean_title = title.strip()[:200] or "Untitled Memory"
        clean_content = content.strip()[:8000]
        tag_list = _normalize_tags(tags)
        digest = _content_hash(kind, clean_title, clean_content)
        created_at = datetime.now(timezone.utc).isoformat()

        with self._lock:
            with self._conn() as conn:
                dup = conn.execute(
                    "SELECT id FROM memories WHERE content_hash = ? LIMIT 1", (digest,)
                ).fetchone()
                if dup is not None:
                    conn.execute("UPDATE memories SET created_at = ? WHERE id = ?", (created_at, dup["id"]))
                    return int(dup["id"])

            vec = self._embed_text(f"[{kind}] {clean_title}\nTags: {', '.join(tag_list)}\n{clean_content[:2000]}")
            blob, dim = self._vec_to_blob(vec)

            with self._conn() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO memories
                        (kind, title, content, project_dir, tags_json, embedding_blob, embedding_dim, created_at, content_hash)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (kind, clean_title, clean_content, project_dir, json.dumps(tag_list), blob, dim, created_at, digest),
                )
                return int(cur.lastrowid or 0)

    def update_memory(
        self,
        memory_id: int,
        title: str,
        content: str,
        tags: list[str] | None = None,
    ) -> bool:
        if memory_id <= 0:
            return False
        clean_title = title.strip()[:200]
        clean_content = content.strip()[:8000]
        if not clean_title or not clean_content:
            return False

        tag_list = _normalize_tags(tags)
        updated_at = datetime.now(timezone.utc).isoformat()

        with self._lock:
            with self._conn() as conn:
                existing = conn.execute("SELECT kind FROM memories WHERE id = ?", (int(memory_id),)).fetchone()
            if existing is None:
                return False
            kind = existing["kind"]

            vec = self._embed_text(f"[{kind}] {clean_title}\nTags: {', '.join(tag_list)}\n{clean_content[:2000]}")
            blob, dim = self._vec_to_blob(vec)

            with self._conn() as conn:
                cur = conn.execute(
                    """
                    UPDATE memories
                    SET title = ?, content = ?, tags_json = ?, embedding_blob = ?, embedding_dim = ?,
                        created_at = ?, content_hash = ?
                    WHERE id = ?
                    """,
                    (
                        clean_title,
                        clean_content,
                        json.dumps(tag_list),
                        blob,
                        dim,
                        updated_at,
                        _content_hash(kind, clean_title, clean_content),
                        int(memory_id),
                    ),
                )
                return (cur.rowcount or 0) > 0

    def delete_memory(self, memory_id: int) -> bool:
        if memory_id <= 0:
            return False
        with self._lock, self._conn() as conn:
            cur = conn.execute("DELETE FROM memories WHERE id = ?", (int(memory_id),))
            return (cur.rowcount or 0) > 0

    def list_memories(self, kind: MemoryKind | None = None, limit: int = 100) -> list[dict[str, Any]]:
        sql = f"SELECT {_MEMORY_COLUMNS} FROM memories "
        params: list[Any] = []
        if kind is not None:
            sql += "WHERE kind = ? "
            params.append(kind)
        sql += "ORDER BY id DESC LIMIT ?"
        params.append(int(limit))
        with self._lock, self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def get_memory(self, memory_id: int) -> dict[str, Any] | None:
        with self._lock, self._conn() as conn:
            row = conn.execute(f"SELECT {_MEMORY_COLUMNS} FROM memories WHERE id = ?", (int(memory_id),)).fetchone()
        return self._row_to_dict(row) if row else None

    def stats(self) -> dict[str, Any]:
        with self._lock, self._conn() as conn:
            kinds = {
                r["kind"]: int(r["n"])
                for r in conn.execute("SELECT kind, COUNT(*) AS n FROM memories GROUP BY kind").fetchall()
            }
            turns = int(conn.execute("SELECT COUNT(*) FROM conversation_turns").fetchone()[0])
        return {
            "memories": sum(kinds.values()),
            "by_kind": kinds,
            "conversation_turns": turns,
            "semantic_search": time.monotonic() >= self._embed_backoff_until and self._ollama is not None,
        }

    # -------------------------------------------------------------- recall --
    def recall(
        self,
        query: str,
        kinds: list[MemoryKind] | None = None,
        limit: int = 6,
        min_score: float = 0.15,
    ) -> list[dict[str, Any]]:
        query_vec = self._embed_query_cached(query)

        sql = (
            "SELECT id, kind, title, content, project_dir, tags_json, embedding_blob, embedding_dim, created_at "
            "FROM memories"
        )
        params: list[Any] = []
        if kinds:
            sql += f" WHERE kind IN ({','.join('?' for _ in kinds)})"
            params.extend(kinds)
        sql += " ORDER BY id DESC LIMIT 400"

        with self._lock, self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()

        total = max(1, len(rows))
        scored: list[dict[str, Any]] = []
        for rank, row in enumerate(rows):
            tags = json.loads(row["tags_json"] or "[]")
            lex = self._lexical_score(query, row["title"], row["content"], tags)
            vec = self._blob_to_vec(row["embedding_blob"], int(row["embedding_dim"] or 0))

            if query_vec is not None and vec is not None and query_vec.shape == vec.shape:
                cos = float(np.dot(query_vec, vec))
                score = 0.8 * max(0.0, cos) + 0.2 * lex
            else:
                score = lex

            # Gentle recency bonus (<= 0.03) so fresh facts win ties.
            if score > 0:
                score += 0.03 * (1.0 - rank / total)

            if score >= min_score:
                item = self._row_to_dict(row)
                item["score"] = round(score, 4)
                scored.append(item)

        scored.sort(key=lambda item: item["score"], reverse=True)
        return scored[:limit]

    def recent_by_type(self, kind: MemoryKind, limit: int = 5) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                f"SELECT {_MEMORY_COLUMNS} FROM memories WHERE kind = ? ORDER BY id DESC LIMIT ?",
                (kind, limit),
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def format_context_for_prompt(self, query: str, max_chars: int = 3200) -> str:
        preferred_stacks = self.recent_by_type("tech_stack", limit=4)
        user_facts = self.recent_by_type("user_fact", limit=6)
        matches = self.recall(query=query, limit=6, min_score=0.15)

        sections: list[str] = []
        if user_facts:
            fact_lines = "\n".join(f"- {m['title']}: {m['content'][:200]}" for m in user_facts)
            sections.append(f"Known Facts About The User:\n{fact_lines}")

        if preferred_stacks:
            stack_lines = "\n".join(f"- {m['title']}: {m['content'][:220]}" for m in preferred_stacks)
            sections.append(f"Preferred Tech Stacks & Conventions:\n{stack_lines}")

        if matches:
            match_lines = "\n".join(
                f"- [{m['kind']} | score={m['score']}] {m['title']}: {m['content'][:320]}" for m in matches
            )
            sections.append(f"Relevant Past Workspaces & Security Patterns:\n{match_lines}")

        if not sections:
            return "No prior cross-session memories stored yet."

        return "\n\n".join(sections)[:max_chars]

    # --------------------------------------------------- assistant helpers --
    def remember_fact(self, text: str, tags: list[str] | None = None) -> int:
        """Store a personal fact/note the user asked the assistant to remember."""
        cleaned = " ".join(text.split()).strip()
        if not cleaned:
            raise ValueError("Nothing to remember.")
        title = cleaned[:80] + ("…" if len(cleaned) > 80 else "")
        return self.add_memory(kind="user_fact", title=title, content=cleaned, tags=(tags or []) + ["fact"])

    def log_turn(self, role: str, text: str, source: str = "text") -> None:
        cleaned = text.strip()[:4000]
        if not cleaned or role not in ("user", "assistant"):
            return
        with self._lock, self._conn() as conn:
            conn.execute(
                "INSERT INTO conversation_turns (role, text, source, created_at) VALUES (?, ?, ?, ?)",
                (role, cleaned, source, datetime.now(timezone.utc).isoformat()),
            )
            # Keep the log bounded.
            conn.execute(
                "DELETE FROM conversation_turns WHERE id NOT IN "
                "(SELECT id FROM conversation_turns ORDER BY id DESC LIMIT 400)"
            )

    def recent_turns(self, limit: int = 8) -> list[dict[str, str]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT role, text, created_at FROM conversation_turns ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [{"role": r["role"], "text": r["text"], "created_at": r["created_at"]} for r in reversed(rows)]

    def clear_conversation(self) -> int:
        with self._lock, self._conn() as conn:
            cur = conn.execute("DELETE FROM conversation_turns")
            return int(cur.rowcount or 0)

    def record_mission_outcome(
        self,
        request_text: str,
        project_dir: str,
        architecture_plan: str,
        security_audit: str,
        client_package: str,
    ) -> None:
        self.add_memory(
            kind="workspace",
            title=f"Project: {request_text[:90]}",
            content=f"Workspace: {project_dir}\n{client_package[:1400]}",
            project_dir=project_dir,
            tags=["workspace", "delivery"],
        )

        stack_excerpt = architecture_plan[:900].strip()
        if stack_excerpt:
            self.add_memory(
                kind="tech_stack",
                title=f"Architecture & Stack: {request_text[:75]}",
                content=stack_excerpt,
                project_dir=project_dir,
                tags=["stack", "architecture"],
            )

        sec_excerpt = security_audit[:1100].strip()
        if sec_excerpt:
            self.add_memory(
                kind="security_pattern",
                title=f"Security Audit Lessons: {request_text[:75]}",
                content=sec_excerpt,
                project_dir=project_dir,
                tags=["security", "owasp", "hardening"],
            )

    # --------------------------------------------------------- backup/restore
    def export_memories_json(self, kind: MemoryKind | None = None, limit: int = 500) -> str:
        rows = self.list_memories(kind=kind, limit=limit)
        payload = {
            "schema": "ultron.memory.backup.v1",
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "count": len(rows),
            "memories": [
                {
                    "kind": r["kind"],
                    "title": r["title"],
                    "content": r["content"],
                    "project_dir": r.get("project_dir", ""),
                    "tags": r.get("tags", []),
                    "created_at": r.get("created_at", ""),
                }
                for r in rows
            ],
        }
        return json.dumps(payload, indent=2, ensure_ascii=False)

    def import_memories_json(self, raw_json: str) -> dict[str, Any]:
        parsed = json.loads(raw_json)
        if isinstance(parsed, dict):
            entries = parsed.get("memories")
        elif isinstance(parsed, list):
            entries = parsed
        else:
            raise ValueError("JSON backup must be an object with a 'memories' list or a list of memory items.")

        if not isinstance(entries, list):
            raise ValueError("Invalid 'memories' field in JSON backup.")

        imported = 0
        skipped = 0
        duplicates = 0

        for item in entries:
            if not isinstance(item, dict):
                skipped += 1
                continue

            raw_kind = str(item.get("kind") or "tech_stack").strip().lower()
            kind: MemoryKind = raw_kind if raw_kind in VALID_KINDS else "tech_stack"  # type: ignore[assignment]

            title = str(item.get("title") or "").strip()[:200]
            content = str(item.get("content") or "").strip()[:8000]
            if not title or not content:
                skipped += 1
                continue

            digest = _content_hash(kind, title, content)
            with self._lock, self._conn() as conn:
                exists = conn.execute("SELECT 1 FROM memories WHERE content_hash = ? LIMIT 1", (digest,)).fetchone()
            if exists is not None:
                duplicates += 1
                skipped += 1
                continue

            raw_tags = item.get("tags")
            tags = [str(t) for t in raw_tags] if isinstance(raw_tags, list) else []
            self.add_memory(
                kind=kind,
                title=title,
                content=content,
                project_dir=str(item.get("project_dir") or "").strip(),
                tags=tags,
            )
            imported += 1

        return {"imported": imported, "skipped": skipped, "duplicates": duplicates}
