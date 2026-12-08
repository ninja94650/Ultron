"""Loopback-only Mission Control API for Electron and the local ULTRON engine."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import platform
import secrets
import sys
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from core.audit_log import AuditLog
from core.guardian import GuardianPolicy, OperationMode, RiskTier, ToolPolicy
from core.llm_gateway import LLMGateway
from core.mission_graph import MissionGraphRuntime
from core.tool_registry import ExecutionContext, ToolRegistry


class ModeRequest(BaseModel):
    mode: OperationMode


class ActionRequest(BaseModel):
    tool_id: str = Field(min_length=1, max_length=128)
    arguments: dict[str, Any] = Field(default_factory=dict)
    capability: str | None = Field(default=None, max_length=32)
    consent_id: str | None = Field(default=None, max_length=128)


class ApprovalRequest(BaseModel):
    approved: bool
    confirmation: str | None = Field(default=None, max_length=128)


class ConsentRequest(BaseModel):
    capability: str = Field(min_length=1, max_length=32)
    tool_id: str = Field(min_length=1, max_length=128)
    arguments: dict[str, Any] = Field(default_factory=dict)
    purpose: str = Field(min_length=3, max_length=240)


def _arguments_digest(arguments: dict[str, Any]) -> str:
    canonical = json.dumps(arguments, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class EventHub:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue] = set()
        self._lock = asyncio.Lock()
        self._recent: deque[dict[str, Any]] = deque(maxlen=100)

    async def publish(self, event_type: str, payload: dict[str, Any]) -> None:
        event = {
            "type": event_type,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            "payload": payload,
        }
        self._recent.append(event)
        async with self._lock:
            subscribers = list(self._subscribers)
        for queue in subscribers:
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                # Drop oldest queued telemetry, never mutate action/audit state.
                try:
                    queue.get_nowait()
                    queue.put_nowait(event)
                except (asyncio.QueueEmpty, asyncio.QueueFull):
                    pass

    async def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        async with self._lock:
            self._subscribers.add(queue)
        return queue

    async def unsubscribe(self, queue: asyncio.Queue) -> None:
        async with self._lock:
            self._subscribers.discard(queue)

    def recent(self) -> list[dict[str, Any]]:
        return list(self._recent)


def create_app(token: str | None = None) -> FastAPI:
    session_token = token or os.getenv("ULTRON_MISSION_TOKEN", "")
    if len(session_token) < 32:
        raise RuntimeError("ULTRON_MISSION_TOKEN must be a random token of at least 32 characters.")

    app = FastAPI(
        title="ULTRON Mission Control",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["null", "file://"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "OPTIONS"],
        allow_headers=["Content-Type", "X-ULTRON-Token"],
    )
    audit = AuditLog()
    registry = ToolRegistry()
    guardian = GuardianPolicy()
    inference_gateway = LLMGateway()
    runtime = MissionGraphRuntime(registry=registry, guardian=guardian, audit=audit)
    events = EventHub()
    consent_grants: dict[str, tuple[str, str, str, float]] = {}
    app.state.mode = OperationMode.SAFE
    for saved_event in audit.list_events(limit=500):
        if saved_event["event_type"] == "mode_changed":
            try:
                app.state.mode = OperationMode(saved_event["payload"]["mode"])
            except (KeyError, ValueError):
                pass
            break
    app.state.runtime = runtime
    app.state.registry = registry
    app.state.audit = audit
    app.state.events = events

    def system_status(_args: dict[str, Any], context: ExecutionContext) -> dict[str, Any]:
        context.checkpoint()
        return {
            "service": "ULTRON Mission Control",
            "engine": "running",
            "python": platform.python_version(),
            "platform": sys.platform,
            "spend_limit_usd": "0",
            "mode": app.state.mode.value,
            "inference": inference_gateway.status(),
        }

    registry.register(
        ToolPolicy(
            tool_id="system.status",
            description="Read basic local ULTRON engine status.",
            risk_tier=RiskTier.READ_ONLY,
        ),
        system_status,
    )

    def authenticate(
        request: Request,
        x_ultron_token: str = Header(default="", alias="X-ULTRON-Token"),
    ) -> None:
        origin = request.headers.get("origin")
        if origin and origin not in {"null", "file://"}:
            raise HTTPException(status_code=403, detail="Mission Control only accepts its local Electron origin.")
        if not hmac.compare_digest(x_ultron_token, session_token):
            raise HTTPException(status_code=401, detail="Unauthorized Mission Control session.")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "ultron-mission-control"}

    @app.get("/api/state")
    async def get_state(_: None = Depends(authenticate)) -> dict[str, Any]:
        return {
            "mode": app.state.mode.value,
            "spend_limit_usd": "0",
            "engine": "running",
            "pending_approvals": runtime.list_pending_approvals(),
            "inference": inference_gateway.status(),
            "recent_events": events.recent()[-20:],
        }

    @app.put("/api/mode")
    async def set_mode(body: ModeRequest, _: None = Depends(authenticate)) -> dict[str, str]:
        app.state.mode = body.mode
        audit.append("mode_changed", {"mode": body.mode.value}, actor="user")
        await events.publish("mode_changed", {"mode": body.mode.value})
        return {"mode": body.mode.value}

    @app.get("/api/tools")
    async def list_tools(_: None = Depends(authenticate)) -> list[dict[str, Any]]:
        return [
            {
                "tool_id": item.tool_id,
                "description": item.description,
                "risk_tier": int(item.risk_tier),
                "reversible": item.reversible,
                "external_transmission": item.external_transmission,
            }
            for item in registry.list_policies()
        ]

    @app.post("/api/consent")
    async def grant_consent(
        body: ConsentRequest,
        _: None = Depends(authenticate),
    ) -> dict[str, Any]:
        if body.capability not in GuardianPolicy.SENSITIVE_CONSENT_CAPABILITIES:
            raise HTTPException(status_code=400, detail="Unknown consent capability.")
        try:
            registered = registry.get(body.tool_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Consent target tool is not registered.") from exc
        if not (registered.policy.external_transmission or registered.policy.requires_explicit_consent):
            raise HTTPException(status_code=400, detail="This tool does not declare an external-data consent requirement.")
        if body.capability not in registered.policy.required_capabilities:
            raise HTTPException(status_code=400, detail="This tool has not declared the requested consent capability.")
        grant_id = secrets.token_urlsafe(32)
        consent_grants[grant_id] = (
            body.capability,
            body.tool_id,
            _arguments_digest(body.arguments),
            time.monotonic() + 60,
        )
        audit.append(
            "explicit_consent_granted",
            {"capability": body.capability, "tool_id": body.tool_id, "purpose_length": len(body.purpose), "expires_in_seconds": 60},
            actor="user",
        )
        await events.publish("consent_granted", {"capability": body.capability, "expires_in_seconds": 60})
        return {"consent_id": grant_id, "expires_in_seconds": 60, "single_use": True}

    @app.post("/api/actions")
    async def create_action(
        body: ActionRequest,
        _: None = Depends(authenticate),
    ) -> dict[str, Any]:
        consent_granted = False
        if body.capability:
            grant = consent_grants.pop(body.consent_id or "", None)
            if (
                grant
                and grant[0] == body.capability
                and grant[1] == body.tool_id
                and grant[2] == _arguments_digest(body.arguments)
                and grant[3] >= time.monotonic()
            ):
                consent_granted = True
        action_id = str(uuid.uuid4())
        try:
            result = await asyncio.to_thread(
                runtime.start_action,
                action_id,
                body.tool_id,
                body.arguments,
                app.state.mode,
                consent_granted=consent_granted,
                capability=body.capability,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if result.get("status") == "awaiting_approval":
            await events.publish("approval_requested", result.get("interrupt", {}))
        else:
            await events.publish("action_result", {"action_id": action_id, **result})
        return {"action_id": action_id, **result}

    @app.get("/api/approvals")
    async def list_approvals(_: None = Depends(authenticate)) -> list[dict[str, Any]]:
        return runtime.list_pending_approvals()

    @app.post("/api/approvals/{action_id}")
    async def decide_approval(
        action_id: str,
        body: ApprovalRequest,
        _: None = Depends(authenticate),
    ) -> dict[str, Any]:
        try:
            result = await asyncio.to_thread(
                runtime.resume_action,
                action_id,
                approved=body.approved,
                confirmation=body.confirmation,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Approval request not found.") from exc
        await events.publish("approval_decided", {"action_id": action_id, **result})
        return {"action_id": action_id, **result}

    @app.post("/api/stop")
    async def global_stop(_: None = Depends(authenticate)) -> dict[str, Any]:
        stop_result = await asyncio.to_thread(runtime.stop_all)
        audit.append("global_stop_requested", stop_result, actor="user")
        await events.publish("global_stop", stop_result)
        return {"stopped": True, **stop_result}

    @app.get("/api/audit")
    async def get_audit(
        limit: int = 100,
        _: None = Depends(authenticate),
    ) -> dict[str, Any]:
        return {"events": audit.list_events(limit=limit), "chain_valid": audit.verify_chain()}

    @app.websocket("/ws/events")
    async def websocket_events(websocket: WebSocket) -> None:
        supplied = websocket.query_params.get("token", "")
        origin = websocket.headers.get("origin")
        if (origin and origin not in {"null", "file://"}) or not hmac.compare_digest(supplied, session_token):
            await websocket.close(code=4401)
            return
        await websocket.accept()
        queue = await events.subscribe()
        try:
            while True:
                event = await queue.get()
                await websocket.send_json(event)
        except WebSocketDisconnect:
            pass
        finally:
            await events.unsubscribe(queue)

    @app.on_event("shutdown")
    async def shutdown_runtime() -> None:
        await asyncio.to_thread(runtime.close)

    return app


def run_mission_control_api(host: str = "127.0.0.1", port: int = 8765) -> None:
    import uvicorn

    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Mission Control API may only bind to loopback.")
    if not 1024 <= int(port) <= 65535:
        raise ValueError("Mission Control API port is outside the allowed range.")
    app = create_app()
    uvicorn.run(app, host=host, port=int(port), log_level="warning", access_log=False)
