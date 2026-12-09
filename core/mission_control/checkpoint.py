import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
class CheckpointStore:
    def __init__(self,db_path: str|Path) -> None:
        self.db_path=str(db_path); self._lock=threading.Lock(); Path(self.db_path).parent.mkdir(parents=True,exist_ok=True)
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS mission_checkpoints (mission_id TEXT PRIMARY KEY,status TEXT NOT NULL,node TEXT NOT NULL,state_json TEXT NOT NULL,updated_at TEXT NOT NULL)""")
    def _connect(self):
        db=sqlite3.connect(self.db_path,timeout=10); db.execute("PRAGMA journal_mode=WAL"); return db
    def save(self,mission_id: str,status: str,node: str,state: dict[str,Any]) -> None:
        if not mission_id or not status or not node: raise ValueError("mission_id, status and node are required")
        encoded=json.dumps(state,sort_keys=True,separators=(",",":"),default=str)
        with self._lock,self._connect() as db:
            db.execute("""INSERT INTO mission_checkpoints VALUES (?,?,?,?,?) ON CONFLICT(mission_id) DO UPDATE SET status=excluded.status,node=excluded.node,state_json=excluded.state_json,updated_at=excluded.updated_at""",(mission_id,status,node,encoded,datetime.now(timezone.utc).isoformat()))
    def load(self,mission_id: str) -> dict[str,Any]|None:
        with self._lock,self._connect() as db: row=db.execute("SELECT mission_id,status,node,state_json,updated_at FROM mission_checkpoints WHERE mission_id=?",(mission_id,)).fetchone()
        if row is None: return None
        return {"mission_id":row[0],"status":row[1],"node":row[2],"state":json.loads(row[3]),"updated_at":row[4]}
    def delete(self,mission_id: str) -> bool:
        with self._lock,self._connect() as db: return db.execute("DELETE FROM mission_checkpoints WHERE mission_id=?",(mission_id,)).rowcount>0
