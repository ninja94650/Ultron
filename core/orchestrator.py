"""Multi-agent mission orchestrator for ULTRON.

Follows AI Developer Studio's Agent Team Playbook:
  Scout -> Architect -> Full-Stack Developer -> Security Engineer -> Test Runner -> Client Delivery
with bounded security remediation loops and optional LangGraph execution.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, TypedDict

from core.model_router import IntelligenceLevel, ModelRouter
from tools.workspace_writer import WorkspaceWriter

try:
    from langgraph.graph import END, StateGraph
except ImportError:  # pragma: no cover
    END = None  # type: ignore[assignment]
    StateGraph = None  # type: ignore[assignment]

log = logging.getLogger(__name__)


class MissionState(TypedDict, total=False):
    request: str
    target_url: str
    project_dir: str
    skills_context: str
    memory_context: str
    screen_context: str
    include_screen: bool
    scout_brief: str
    architecture_plan: str
    code_blueprint: str
    security_audit: str
    security_scan_summary: str
    has_blocking_security: bool
    security_loop_count: int
    max_security_loops: int
    test_summary: str
    tests_passed: bool
    client_package: str
    written_files: list[str]


class _MissionRunner:
    def __init__(
        self,
        router: ModelRouter,
        writer: WorkspaceWriter | None = None,
        skills_manager: Any = None,
        memory_store: Any = None,
        voice_engine: Any = None,
    ) -> None:
        self.router = router
        self.writer = writer or WorkspaceWriter()
        self.skills_manager = skills_manager
        self.memory_store = memory_store
        self.voice_engine = voice_engine

    def _ask_level(self, level: IntelligenceLevel, system: str, user: str, fallback: str) -> str:
        decision = self.router.select(user, level=level)
        if decision.provider == "deterministic":
            return fallback
        try:
            resp = self.router.complete(
                [{"role": "system", "content": system}, {"role": "user", "content": user}],
                level=level,
                json_mode=False,
            )
            return resp.get("content") or fallback
        except Exception as exc:
            log.debug("Orchestrator LLM fallback (%s): %s", level.name, exc)
            return fallback

    def scout(self, state: MissionState) -> MissionState:
        proj_dir = state.get("project_dir") or str(self.writer.create_project_dir(state.get("request", "mission")))
        req = state.get("request", "")
        url = state.get("target_url", "")
        brief = self._ask_level(
            IntelligenceLevel.LIGHTWEIGHT,
            "You are the Scout agent. Produce a concise 5-bullet scope & reuse brief.",
            f"Request: {req}\nTarget URL: {url}\nMemory:\n{state.get('memory_context', '')[:600]}",
            fallback=f"Scope brief for: {req}" + (f" (reference: {url})" if url else ""),
        )
        return {**state, "project_dir": proj_dir, "scout_brief": brief}

    def architect(self, state: MissionState) -> MissionState:
        plan = self._ask_level(
            IntelligenceLevel.REASONING,
            "You are the Architect agent. Output a minimal, secure component & file plan.",
            f"Brief:\n{state.get('scout_brief', '')}\nSkills:\n{state.get('skills_context', '')[:800]}",
            fallback=f"Architecture plan for {state.get('request', '')}: modular design, input validation, unit tests.",
        )
        return {**state, "architecture_plan": plan}

    def developer(self, state: MissionState) -> MissionState:
        blueprint = self._ask_level(
            IntelligenceLevel.SPECIALIST,
            (
                "You are the Full-Stack Developer agent. Produce a concise implementation blueprint "
                "AND output any code files using fenced blocks with `### FILE: relative/path.py` headers."
            ),
            f"Architecture:\n{state.get('architecture_plan', '')}\n"
            f"Security feedback:\n{state.get('security_audit', '')[:500]}\n"
            f"Test feedback:\n{state.get('test_summary', '')[:500]}",
            fallback=f"# Code Blueprint\n\nRequest: {state.get('request', '')}\n\n## Plan\n{state.get('architecture_plan', '')}\n",
        )
        written = list(state.get("written_files", []))
        proj_dir = state.get("project_dir", "")
        if proj_dir:
            self.writer.write_file(proj_dir, "docs/CODE_BLUEPRINT.md", blueprint)
            if "docs/CODE_BLUEPRINT.md" not in written:
                written.append("docs/CODE_BLUEPRINT.md")
            # Extract and write any `### FILE: <rel_path>` fenced code blocks
            for match in re.finditer(r"###\s*FILE:\s*([^\n\r]+)\s*\r?\n```[a-zA-Z0-9_-]*\r?\n(.*?)```", blueprint, re.DOTALL):
                rel_path = match.group(1).strip().strip("`")
                code = match.group(2)
                if rel_path:
                    try:
                        self.writer.write_file(proj_dir, rel_path, code)
                        if rel_path not in written:
                            written.append(rel_path)
                    except ValueError as exc:
                        log.warning("Skipped unsafe file path %s: %s", rel_path, exc)
        return {**state, "code_blueprint": blueprint, "written_files": written}

    def security(self, state: MissionState) -> MissionState:
        loops = int(state.get("security_loop_count", 0)) + 1
        blueprint = state.get("code_blueprint", "")
        lower = blueprint.lower()
        blocking = any(bad in lower for bad in ("eval(", "exec(", "shell=true", "pickle.loads"))
        summary = "Blocking unsafe pattern detected." if blocking else "No blocking security issues detected."
        audit = self._ask_level(
            IntelligenceLevel.SPECIALIST,
            "You are the independent Security Engineer. Check auth, input validation, secrets, and injection risks.",
            f"Blueprint:\n{blueprint[:1500]}",
            fallback=summary,
        )
        proj_dir = state.get("project_dir", "")
        written = list(state.get("written_files", []))
        if proj_dir:
            self.writer.write_file(proj_dir, "docs/SECURITY_AUDIT.md", audit)
            if "docs/SECURITY_AUDIT.md" not in written:
                written.append("docs/SECURITY_AUDIT.md")
        return {
            **state,
            "security_audit": audit,
            "security_scan_summary": summary,
            "has_blocking_security": blocking,
            "security_loop_count": loops,
            "written_files": written,
        }

    def test_runner(self, state: MissionState) -> MissionState:
        proj_dir = state.get("project_dir", "")
        if not proj_dir or not Path(proj_dir).is_dir():
            return {**state, "test_summary": "No project directory to test.", "tests_passed": True}
        test_files = list(Path(proj_dir).rglob("test_*.py"))
        if not test_files:
            return {**state, "test_summary": "Blueprint and security audit generated (no test_*.py files found).", "tests_passed": True}
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "unittest", "discover", "-s", ".", "-v"],
                cwd=proj_dir,
                capture_output=True,
                text=True,
                timeout=30,
            )
            passed = proc.returncode == 0
            status = "PASSED" if passed else f"FAILED (exit {proc.returncode})"
            tail = (proc.stdout + "\n" + proc.stderr).strip()[-600:]
            return {**state, "test_summary": f"Tests {status}:\n{tail}", "tests_passed": passed}
        except Exception as exc:
            return {**state, "test_summary": f"Test execution error: {exc}", "tests_passed": False}

    def delivery(self, state: MissionState) -> MissionState:
        pkg = (
            f"Brief:\n{state.get('scout_brief', '')}\n\n"
            f"Security:\n{state.get('security_scan_summary', '')}\n\n"
            f"Tests:\n{state.get('test_summary', '')}"
        )
        return {**state, "client_package": pkg}

    def invoke(self, initial_state: MissionState) -> MissionState:
        state = self.scout(initial_state)
        state = self.architect(state)
        max_loops = max(1, int(state.get("max_security_loops", 2)))
        while True:
            state = self.developer(state)
            state = self.security(state)
            if not state.get("has_blocking_security") or int(state.get("security_loop_count", 0)) >= max_loops:
                break
        state = self.test_runner(state)
        if not state.get("tests_passed", True):
            state = self.developer(state)
            state = self.test_runner(state)
        return self.delivery(state)


def build_ultron_graph(
    router: ModelRouter,
    writer: WorkspaceWriter | None = None,
    skills_manager: Any = None,
    memory_store: Any = None,
    voice_engine: Any = None,
) -> Any:
    """Build the ULTRON mission pipeline (LangGraph when installed, lightweight runner otherwise)."""
    runner = _MissionRunner(
        router=router,
        writer=writer,
        skills_manager=skills_manager,
        memory_store=memory_store,
        voice_engine=voice_engine,
    )
    if StateGraph is None or END is None:
        return runner

    graph = StateGraph(MissionState)
    graph.add_node("scout", runner.scout)
    graph.add_node("architect", runner.architect)
    graph.add_node("developer", runner.developer)
    graph.add_node("security", runner.security)
    graph.add_node("test_runner", runner.test_runner)
    graph.add_node("delivery", runner.delivery)

    graph.set_entry_point("scout")
    graph.add_edge("scout", "architect")
    graph.add_edge("architect", "developer")
    graph.add_edge("developer", "security")

    def _route_security(state: MissionState) -> str:
        if state.get("has_blocking_security") and int(state.get("security_loop_count", 0)) < int(
            state.get("max_security_loops", 2)
        ):
            return "developer"
        return "test_runner"

    graph.add_conditional_edges("security", _route_security, {"developer": "developer", "test_runner": "test_runner"})
    graph.add_edge("test_runner", "delivery")
    graph.add_edge("delivery", END)
    return graph.compile()
