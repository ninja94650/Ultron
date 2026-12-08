import hashlib
import json
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any
from .audit import AuditLog
from .policy import RiskTier
def action_digest(tool_name: str,arguments: dict[str,Any]) -> str:
    raw=json.dumps({"tool":tool_name,"arguments":arguments},sort_keys=True,separators=(",",":"),ensure_ascii=False,default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
@dataclass(frozen=True)
class ApprovalRequest:
    request_id: str
    action_id: str
    tool_name: str
    digest: str
    tier: RiskTier
    expires_at: float
    confirmation_phrase: str
class ApprovalManager:
    def __init__(self,audit: AuditLog,ttl_seconds: int=90) -> None:
        self.audit=audit; self.ttl_seconds=max(15,min(int(ttl_seconds),300)); self._pending={}; self._granted={}; self._lock=threading.Lock()
    def request(self,action_id: str,tool_name: str,arguments: dict[str,Any],tier: RiskTier) -> ApprovalRequest:
        digest=action_digest(tool_name,arguments)
        req=ApprovalRequest(secrets.token_urlsafe(18),action_id,tool_name,digest,tier,time.time()+self.ttl_seconds,f"APPROVE {digest[:8].upper()}")
        with self._lock: self._pending[req.request_id]=req
        self.audit.record("approval_requested",action_id,details={"tool":tool_name,"tier":int(tier),"digest":digest,"expires_at":req.expires_at})
        return req
    def approve(self,request_id: str,arguments: dict[str,Any],typed_confirmation: str="") -> bool:
        with self._lock:
            req=self._pending.pop(request_id,None)
            if req is None or req.expires_at<time.time():
                if req: self.audit.record("approval_expired",req.action_id)
                return False
            if action_digest(req.tool_name,arguments)!=req.digest:
                self.audit.record("approval_rejected",req.action_id,details={"reason":"digest_mismatch"}); return False
            if req.tier==RiskTier.CRITICAL and not secrets.compare_digest(typed_confirmation.strip(),req.confirmation_phrase):
                self.audit.record("approval_rejected",req.action_id,details={"reason":"typed_confirmation_mismatch"}); return False
            self._granted[req.request_id]=req
        self.audit.record("approval_granted",req.action_id,details={"tool":req.tool_name,"tier":int(req.tier)}); return True
    def consume(self,request_id: str,tool_name: str,arguments: dict[str,Any]) -> bool:
        with self._lock: req=self._granted.pop(request_id,None)
        if req is None or req.expires_at<time.time(): return False
        valid=req.tool_name==tool_name and req.digest==action_digest(tool_name,arguments)
        self.audit.record("approval_consumed" if valid else "approval_rejected",req.action_id,details={"tool":tool_name})
        return valid
    def deny(self,request_id: str,actor: str="user") -> bool:
        with self._lock: req=self._pending.pop(request_id,None)
        if req is None: return False
        self.audit.record("approval_denied",req.action_id,actor=actor,details={"tool":req.tool_name}); return True
    def expire_request(self,request_id: str) -> bool:
        with self._lock:
            req=self._pending.pop(request_id,None)
            self._granted.pop(request_id,None)
        if req is None: return False
        self.audit.record("approval_expired",req.action_id,details={"tool":req.tool_name})
        return True
