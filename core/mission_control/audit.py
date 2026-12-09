import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
class AuditLog:
    def __init__(self,db_path: str|Path) -> None:
        self.db_path=str(db_path); self._lock=threading.Lock(); Path(self.db_path).parent.mkdir(parents=True,exist_ok=True)
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS mission_audit (id INTEGER PRIMARY KEY AUTOINCREMENT, occurred_at TEXT NOT NULL, event TEXT NOT NULL, action_id TEXT NOT NULL DEFAULT '', actor TEXT NOT NULL DEFAULT 'system', details_json TEXT NOT NULL DEFAULT '{}')""")
    def _connect(self):
        db=sqlite3.connect(self.db_path,timeout=10); db.execute("PRAGMA journal_mode=WAL"); return db
    def record(self,event: str,action_id: str="",actor: str="system",details: dict[str,Any]|None=None) -> int:
        if not event.strip(): raise ValueError("Audit event is required")
        payload=json.dumps(details or {},sort_keys=True,separators=(",",":"),default=str)
        with self._lock,self._connect() as db:
            cur=db.execute("INSERT INTO mission_audit (occurred_at,event,action_id,actor,details_json) VALUES (?,?,?,?,?)",(datetime.now(timezone.utc).isoformat(),event,action_id,actor,payload))
            return int(cur.lastrowid)
    def recent(self,limit: int=100) -> list[dict[str,Any]]:
        with self._lock,self._connect() as db:
            rows=db.execute("SELECT id,occurred_at,event,action_id,actor,details_json FROM mission_audit ORDER BY id DESC LIMIT ?",(max(1,min(int(limit),1000)),)).fetchall()
        return [{"id":r[0],"occurred_at":r[1],"event":r[2],"action_id":r[3],"actor":r[4],"details":json.loads(r[5])} for r in rows]
