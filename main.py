"""ULTRON entry point.

Run:            python main.py
Self-check:     python main.py --diagnostics
Options:        --no-voice (disable mic + speech), --no-sentinel, --no-greeting
"""

from __future__ import annotations

import argparse
import logging
import importlib
import os
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

from core.assistant import AssistantReply, UltronAssistant
from core.config import env_bool, load_dotenv
from core.chat_llm import ChatLLM
from core.model_router import ModelRouter
from core.orchestrator import build_ultron_graph
from core.logging_setup import setup_logging
from core.live_session import LiveVoiceSession
from core.mission_control.bridge import bridge_from_environment
from core.mission_control.stop import StopController
from core.persona import honorific, startup_greeting
from core.scheduler import Reminder, ReminderScheduler
from core.sentinel import Alert, Sentinel
from memory.store import MemoryKind, UltronMemoryStore
from tools.skills_manager import SkillsManager
from tools.system_tools import build_tools
from tools.workspace_writer import WorkspaceWriter
from triggers.clap_listener import DoubleClapListener
from triggers.remote_pwa import RemotePWAServer
from triggers.tray_ui import MemoryFilterKind, UltronDesktopUI
from voice.tts_engine import UltronVoiceEngine


log = logging.getLogger(__name__)


def _find_latest_workspace(writer: WorkspaceWriter, tracked: Path | None) -> Path | None:
    if tracked is not None and tracked.exists() and tracked.is_dir():
        return tracked

    if not writer.base_path.exists():
        return None

    subdirs = [p for p in writer.base_path.iterdir() if p.is_dir()]
    if not subdirs:
        return None

    return max(subdirs, key=lambda p: p.stat().st_mtime)


def run_diagnostics() -> int:
    """Print a JARVIS-style systems check. Exit code 0 when the essentials are present."""
    print("ULTRON diagnostics\n" + "=" * 60)
    optional = {
        "sounddevice": "microphone + audio playback",
        "whisper": "voice-to-text (openai-whisper)",
        "ollama": "local LLM / embeddings / vision client",
        "openai": "cloud LLM / TTS / vision client (optional)",
        "mss": "screen capture",
        "PIL": "image handling",
        "pystray": "system tray",
        "tkinter": "desktop UI + HUD",
        "psutil": "sentinel (system monitoring)",
        "pyttsx3": "offline speech fallback",
        "langgraph": "agent pipeline",
        "numpy": "audio + embeddings",
    }
    missing_critical = []
    for mod, purpose in optional.items():
        try:
            importlib.import_module(mod)
            print(f"  [ OK ] {mod:<12} {purpose}")
        except Exception as exc:  # ImportError or OSError (PortAudio)
            print(f"  [MISS] {mod:<12} {purpose}  ({type(exc).__name__})")
            if mod in ("numpy", "PIL", "tkinter", "pystray", "langgraph"):
                missing_critical.append(mod)

    try:
        import sounddevice as sd

        inputs = [d["name"] for d in sd.query_devices() if d.get("max_input_channels", 0) > 0]
        print(f"\n  Microphones found: {len(inputs)}" + (f" (e.g. {inputs[0]})" if inputs else ""))
    except Exception as exc:
        print(f"\n  Microphone check skipped: {exc}")

    try:
        from ollama import Client

        client = Client(host=os.getenv("OLLAMA_HOST", "http://localhost:11434"), timeout=4)
        models = [getattr(m, "model", None) or m.get("model", "?") for m in client.list().models]  # type: ignore[union-attr]
        print(f"  Ollama reachable. Models: {', '.join(models[:8]) or 'none pulled'}")
        wanted = {
            "chat": os.getenv("OLLAMA_CHAT_MODEL", "qwen2.5:7b-instruct"),
            "vision": os.getenv("OLLAMA_VISION_MODEL", "qwen2.5vl:7b"),
            "embeddings": os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text"),
        }
        for role, name in wanted.items():
            have = any(name.split(":")[0] in m for m in models)
            print(f"    {'OK  ' if have else 'MISS'} {role}: {name}" + ("" if have else f"   -> ollama pull {name}"))
    except Exception as exc:
        print(f"  Ollama not reachable ({type(exc).__name__}); memory falls back to keyword search, "
              "the assistant to built-in commands.")

    print(f"\n  Cloud key configured: {'yes' if os.getenv('CLOUD_API_KEY') else 'no'}")
    print(f"  Vision provider: {os.getenv('VISION_PROVIDER', 'auto')} | TTS provider: {os.getenv('TTS_PROVIDER', 'auto')}")
    print(f"  Wake word: {'ON' if env_bool('ULTRON_WAKE_WORD', False) else 'off'} | "
          f"Conversation mode: {'ON' if env_bool('ULTRON_CONVERSATION_MODE', True) else 'off'}")
    print("=" * 60)
    return 1 if missing_critical else 0


def main(argv: list[str] | None = None) -> None:
    load_dotenv()
    setup_logging()
    parser = argparse.ArgumentParser(description="ULTRON assistant")
    parser.add_argument("--diagnostics", action="store_true", help="run a systems check and exit")
    parser.add_argument("--no-voice", action="store_true", help="disable microphone and speech")
    parser.add_argument("--no-sentinel", action="store_true", help="disable background monitoring")
    parser.add_argument("--no-greeting", action="store_true", help="skip the spoken startup greeting")
    parser.add_argument("--remote", action="store_true", help="enable encrypted Remote PWA server for phone access")
    parser.add_argument("--show-hud", action="store_true", help="open the Assistant HUD window on startup")
    args = parser.parse_args(argv)

    if args.diagnostics:
        sys.exit(run_diagnostics())
    if args.no_voice:
        os.environ["TTS_ENABLED"] = "false"
        os.environ["VOICE_ENABLED"] = "false"

    h = honorific()
    app = SimpleNamespace(ui=None, listener=None, assistant=None, remote=None, bridge=None)  # late-bound collaborators
    stop_controller = StopController()

    # ---- HUD orb state: speaking > thinking > listening > idle --------------------------------
    flags = {"speaking": False, "listening": False, "inflight": 0}
    flag_lock = threading.Lock()

    def refresh_hud_state() -> None:
        if app.ui is None:
            return
        with flag_lock:
            if flags["speaking"]:
                state = "speaking"
            elif flags["inflight"] > 0:
                state = "thinking"
            elif flags["listening"]:
                state = "listening"
            else:
                state = "idle"
        app.ui.hud_state(state)

    def on_speaking_changed(speaking: bool) -> None:
        with flag_lock:
            flags["speaking"] = speaking
        refresh_hud_state()

    def on_listening_changed(listening: bool) -> None:
        with flag_lock:
            flags["listening"] = listening
        refresh_hud_state()

    # ---- core services ----------------------------------------------------------------------
    router = ModelRouter()
    writer = WorkspaceWriter()
    skills_manager = SkillsManager("skills")
    memory_store = UltronMemoryStore()
    voice_engine = UltronVoiceEngine(on_speaking_changed=on_speaking_changed)

    def on_live_status(text: str) -> None:
        if text == "Gemini Live is off." and app.listener is not None:
            app.listener.set_live_mode(False)
        if app.ui is not None:
            app.ui.hud_message("system", text)

    live_session = LiveVoiceSession(
        on_text=lambda speaker, text: app.ui.hud_message(speaker, text) if app.ui is not None else None,
        on_status=on_live_status,
    )

    skills_status = skills_manager.sync_skills()
    log.info("Skills ready: %s", skills_status)

    graph = build_ultron_graph(
        router,
        writer=writer,
        skills_manager=skills_manager,
        memory_store=memory_store,
        voice_engine=voice_engine,
    )
    max_loops = int(os.getenv("MAX_SECURITY_LOOPS", "2"))

    state_lock = threading.Lock()
    latest_workspace: Path | None = None

    def get_latest_workspace() -> Path | None:
        with state_lock:
            current = latest_workspace
        return _find_latest_workspace(writer, current)

    def sync_skills_now() -> dict:
        return skills_manager.sync_skills()

    def save_preference(kind: MemoryKind, title: str, content: str, tags: list[str]) -> int:
        mem_id = memory_store.add_memory(kind=kind, title=title, content=content, tags=tags)
        voice_engine.speak(f"Noted. {title} has been committed to long-term memory.")
        return mem_id

    def list_memories_by_filter(kind_filter: MemoryFilterKind):
        kind = None if kind_filter == "all" else kind_filter
        return memory_store.list_memories(kind=kind, limit=150)

    def update_memory_by_id(memory_id: int, title: str, content: str, tags: list[str]) -> bool:
        return memory_store.update_memory(memory_id=memory_id, title=title, content=content, tags=tags)

    def delete_memory_by_id(memory_id: int) -> bool:
        return memory_store.delete_memory(memory_id)

    def export_memories_by_filter(kind_filter: MemoryFilterKind) -> str:
        kind = None if kind_filter == "all" else kind_filter
        return memory_store.export_memories_json(kind=kind, limit=500)

    def import_memories_from_json(raw_json: str) -> dict:
        return memory_store.import_memories_json(raw_json)

    def inspect_screen_now(question: str) -> str:
        return "Screen analysis is temporarily blocked until Mission Control provides a per-capture cloud-transmission consent prompt."

    def inspect_for_assistant(question: str, mode: str, reuse_last: bool) -> dict:
        return {"analysis": "Screen analysis is blocked until explicit per-capture cloud-transmission consent is implemented.", "spoken": ""}

    # ---- missions (LangGraph pipeline) --------------------------------------------------------
    def run_mission(request_text: str, target_url: str) -> dict:
        nonlocal latest_workspace
        # The current legacy graph writes model-generated files and executes project tests
        # directly on the host. Keep it disabled until a disposable, network-restricted
        # execution adapter is implemented and registered with Mission Control.
        return {
            "project_dir": "",
            "written_files": [],
            "client_package": "Mission execution is paused: the isolated code-runner sandbox is not ready. Developer Studio remains available for workspace design work; execution will be enabled after sandbox verification.",
            "tests_passed": False,
            "blocked": True,
        }
        initial_state = {
            "request": request_text,
            "target_url": target_url,
            "project_dir": "",
            "skills_context": skills_manager.load_skills_context(),
            "memory_context": memory_store.format_context_for_prompt(request_text),
            "screen_context": "",
            "include_screen": False,
            "scout_brief": "",
            "architecture_plan": "",
            "code_blueprint": "",
            "security_audit": "",
            "security_scan_summary": "",
            "has_blocking_security": False,
            "security_loop_count": 0,
            "max_security_loops": max_loops,
            "test_summary": "",
            "client_package": "",
            "written_files": [],
        }
        try:
            result = graph.invoke(initial_state)
        except Exception as exc:
            if app.assistant is not None and env_bool("ULTRON_ANNOUNCE_MISSIONS", True):
                app.assistant.announce(f"The mission failed, {h}: {str(exc)[:160]}", urgent=True, kind="alert")
            raise

        proj_dir_str = result.get("project_dir", "")
        if proj_dir_str:
            with state_lock:
                latest_workspace = Path(proj_dir_str)

        files = result.get("written_files", [])
        files_summary = "\n".join(f"  - {f}" for f in files) or "  - docs/CODE_BLUEPRINT.md"
        cycles = result.get("security_loop_count", 1)
        result["client_package"] = (
            f"Saved to: {proj_dir_str}\n"
            f"Security Audit Cycles: {cycles}\n"
            f"Files written:\n{files_summary}\n\n" + result.get("client_package", "")
        )

        if app.assistant is not None and env_bool("ULTRON_ANNOUNCE_MISSIONS", True):
            blocking = " Blocking security findings remain, so review the audit." if result.get("has_blocking_security") else ""
            where = Path(proj_dir_str).name if proj_dir_str else "the workspace"
            app.assistant.announce(
                f"Mission complete, {h}. {max(len(files), 1)} files written to {where} after {cycles} security "
                f"audit cycle{'s' if cycles != 1 else ''}.{blocking}",
                kind="mission",
            )
        return result

    # ---- proactive services -------------------------------------------------------------------
    def on_reminder(reminder: Reminder) -> None:
        if reminder.kind == "timer":
            msg = reminder.text if reminder.text.lower().startswith("your") else f"Your timer is up, {h}: {reminder.text}."
        elif reminder.missed:
            msg = f"{h.capitalize()}, you missed a reminder while I was offline: {reminder.text}."
        else:
            msg = f"Reminder, {h}: {reminder.text}."
        if app.assistant is not None:
            app.assistant.announce(msg, urgent=True, kind="reminder")
        if app.ui is not None:
            app.ui.hud_state("alert")
            app.ui.show_hud()

    def on_sentinel_alert(alert: Alert) -> None:
        if app.assistant is not None:
            app.assistant.announce(f"A heads-up, {h}: {alert.message}", urgent=alert.severity == "critical", kind="alert")
        if app.ui is not None:
            app.ui.hud_state("alert")

    scheduler = ReminderScheduler(on_fire=on_reminder)
    sentinel = Sentinel(on_alert=on_sentinel_alert)

    # ---- assistant brain ----------------------------------------------------------------------
    def start_mission_via_ui(request_text: str, target_url: str) -> None:
        if app.ui is not None:
            app.ui.start_mission(request_text, target_url)

    tools = build_tools(
        memory_store,
        scheduler,
        sentinel,
        inspect_screen=inspect_for_assistant,
        start_mission=start_mission_via_ui,
        get_latest_workspace=get_latest_workspace,
    )

    conversation_mode = env_bool("ULTRON_CONVERSATION_MODE", True)

    def on_assistant_reply(reply: AssistantReply, source: str) -> None:
        with flag_lock:
            flags["inflight"] = max(0, flags["inflight"] - 1)
        if app.ui is not None and not reply.silent and reply.text:
            app.ui.hud_message("ultron", reply.text)
        if app.ui is not None:
            app.ui.hud_approval(reply.approval_action)
        if app.remote is not None:
            if not reply.silent and reply.text:
                app.remote.add_message("ultron", reply.text)
            app.remote.set_pending_approval(reply.approval_action or None)
        refresh_hud_state()

        if source == "voice" and not reply.silent and app.listener is not None and (reply.expects_reply or conversation_mode):
            def _follow_up() -> None:
                voice_engine.wait_until_idle(45)
                app.listener.open_follow_up_window()

            threading.Thread(target=_follow_up, name="ultron-followup", daemon=True).start()

    def on_assistant_event(kind: str, text: str) -> None:
        if app.ui is not None:
            app.ui.hud_message("alert" if kind in ("alert", "reminder") else "system", text)
        if app.remote is not None:
            app.remote.add_message("alert" if kind in ("alert", "reminder") else "system", text)

    assistant = UltronAssistant(
        memory=memory_store,
        tools=tools,
        llm=ChatLLM(),
        voice=voice_engine,
        scheduler=scheduler,
        sentinel=sentinel,
        auto_confirm=lambda: bool(app.ui and app.ui.auto_run_enabled()),
        on_reply=on_assistant_reply,
        on_event=on_assistant_event,
        speak_text_replies=env_bool("ULTRON_SPEAK_TEXT_REPLIES", True),
    )
    app.assistant = assistant

    def submit_to_assistant(text: str, source: str) -> None:
        with flag_lock:
            flags["inflight"] += 1
        refresh_hud_state()
        assistant.submit(text, source)

    # ---- voice routing -----------------------------------------------------------------------
    voice_mode = os.getenv("ULTRON_VOICE_MODE", "assistant").strip().lower()  # assistant | request_box (v1 behaviour)

    def on_transcript(text: str) -> None:
        if voice_mode == "request_box":
            app.ui.set_request_text(text)
            return
        app.ui.hud_message("user", text)
        submit_to_assistant(text, "voice")

    def on_double_clap() -> None:
        voice_engine.interrupt()
        app.ui.wake()
        if env_bool("ULTRON_CLAP_ACK", True) and voice_mode != "request_box":
            voice_engine.speak(f"Yes, {h}?")

    def on_listen_now() -> None:
        if app.listener is None or not app.listener.listen_once():
            app.ui.hud_message("system", "The microphone is busy, paused, or voice input is disabled.")

    def on_hud_text(text: str) -> None:
        submit_to_assistant(text, "text")

    def on_briefing() -> None:
        submit_to_assistant("daily briefing", "text")

    def on_toggle_sentinel(enabled: bool) -> None:
        sentinel.set_enabled(enabled)
        app.ui.hud_message("system", f"Sentinel monitoring {'enabled' if enabled else 'paused'}.")

    def on_toggle_mute_mic(muted: bool) -> None:
        if app.listener is not None:
            app.listener.set_paused(muted)

    def stop_live_voice() -> None:
        if app.listener is not None:
            set_live_mode = getattr(app.listener, "set_live_mode", None)
            if callable(set_live_mode):
                set_live_mode(False)
        live_session.stop()
        voice_engine.interrupt()

    def on_toggle_live_voice() -> None:
        if live_session.is_running:
            stop_live_voice()
            return
        if not live_session.api_key:
            app.ui.hud_message("system", "Set GEMINI_API_KEY in your local .env to use Gemini Live.")
            return
        if app.listener is None or not app.listener.set_live_mode(True):
            app.ui.hud_message("system", "Live voice is unavailable while the microphone is busy or muted.")
            return
        voice_engine.interrupt()
        if not live_session.start():
            app.listener.set_live_mode(False)
            app.ui.hud_message("system", "Could not start Gemini Live.")

    def get_live_telemetry() -> dict:
        snap = sentinel.snapshot()
        res_snap = getattr(getattr(router, "resources", None), "snapshot", lambda: None)()
        with flag_lock:
            if flags["speaking"]:
                state = "speaking"
            elif flags["inflight"] > 0:
                state = "thinking"
            elif flags["listening"]:
                state = "listening"
            else:
                state = "idle"
        return {
            "state": state,
            "cpu_percent": snap.cpu_percent,
            "ram_percent": snap.mem_percent,
            "disk_free_gb": getattr(res_snap, "disk_free_gb", None),
            "active_tasks": getattr(res_snap, "active_tasks", 0),
            "loaded_models": getattr(res_snap, "loaded_models", 0),
            "mic_muted": bool(getattr(app.listener, "is_paused", lambda: False)()),
            "sentinel": bool(getattr(sentinel, "is_enabled", lambda: True)()),
        }

    # ---- optional Remote PWA server (private phone access) ----------------------------------
    remote_enabled = args.remote or env_bool("ULTRON_REMOTE_ENABLED", False)
    remote_server: RemotePWAServer | None = None
    if remote_enabled:
        def on_remote_chat(text: str) -> None:
            if app.ui is not None:
                app.ui.hud_message("user", f"[Phone] {text}")
            submit_to_assistant(text, "remote")

        def on_remote_approval(approved: bool) -> None:
            submit_to_assistant("yes" if approved else "no", "remote")

        def on_remote_action(action: str) -> dict:
            if action == "privacy":
                on_toggle_mute_mic(True)
                stop_live_voice()
                sentinel.set_enabled(False)
                if app.ui is not None:
                    app.ui.hud_message("system", "Privacy Shutdown activated from paired phone.")
                return {"ok": True, "action": "privacy"}
            if action == "emergency_stop":
                stop_live_voice()
                on_toggle_mute_mic(True)
                sentinel.set_enabled(False)
                if app.ui is not None:
                    app.ui.hud_message("alert", "EMERGENCY STOP activated from paired phone.")
                return {"ok": True, "action": "emergency_stop"}
            return {"ok": False}

        remote_host = os.getenv("ULTRON_REMOTE_HOST", "0.0.0.0").strip() or "0.0.0.0"
        remote_port = int(os.getenv("ULTRON_REMOTE_PORT", "8443"))
        allow_http_local = env_bool("ULTRON_REMOTE_ALLOW_HTTP_LOCAL", False)
        remote_server = RemotePWAServer(
            get_telemetry=get_live_telemetry,
            on_chat=on_remote_chat,
            on_approval=on_remote_approval,
            on_action=on_remote_action,
            host=remote_host,
            port=remote_port,
            use_tls=not allow_http_local,
            allow_http_local=allow_http_local,
        )
        app.remote = remote_server

    # ---- UI + listener ------------------------------------------------------------------------
    ui = UltronDesktopUI(
        on_submit_mission=run_mission,
        on_sync_skills=sync_skills_now,
        get_latest_workspace=get_latest_workspace,
        on_save_preference=save_preference,
        on_list_memories=list_memories_by_filter,
        on_update_memory=update_memory_by_id,
        on_delete_memory=delete_memory_by_id,
        on_export_memories=export_memories_by_filter,
        on_import_memories=import_memories_from_json,
        on_inspect_screen=inspect_screen_now,
        on_silence_voice=stop_live_voice,
        on_hud_message=on_hud_text,
        on_listen_now=on_listen_now,
        on_briefing=on_briefing,
        on_toggle_sentinel=on_toggle_sentinel,
        on_toggle_mute_mic=on_toggle_mute_mic,
        on_toggle_live_voice=on_toggle_live_voice,
        is_live_voice_active=lambda: live_session.is_running,
        get_telemetry=get_live_telemetry,
        on_emergency_stop=stop_live_voice,
        on_pair_phone=(lambda: remote_server.create_pairing_code()) if remote_server is not None else None,
        on_revoke_phones=(lambda: remote_server.devices.revoke_all()) if remote_server is not None else None,
    )
    app.ui = ui

    clap_listener = DoubleClapListener(
        on_double_clap=on_double_clap,
        on_transcript=on_transcript,
        on_status=ui.set_status,
        is_speaking=lambda: voice_engine.is_speaking,
        on_listening_changed=on_listening_changed,
        on_live_audio=live_session.push_audio,
    )
    app.listener = clap_listener

    def bridge_status() -> dict:
        return {
            "engine": "running",
            "missionControlReady": app.assistant is not None,
            "developerStudio": {"runnerAvailable": False, "executionEnabled": False},
            "permissions": {"defaultMode": "safe", "unknownTools": "deny"},
        }

    def bridge_stop() -> dict:
        stop_controller.stop("electron_stop_request")
        stop_live_voice()
        if app.ui is not None:
            app.ui.hud_message("alert", "STOP received from the authenticated desktop shell. Active voice I/O was interrupted.")
        return {"scope": "voice_io", "generation": stop_controller.generation, "executionProcesses": 0}

    bridge = bridge_from_environment(bridge_status, bridge_stop)
    app.bridge = bridge

    def shutdown() -> None:
        if bridge is not None:
            bridge.close()
        if remote_server is not None:
            remote_server.stop()
        stop_live_voice()
        clap_listener.stop()
        scheduler.stop()
        sentinel.stop()
        assistant.shutdown()
        voice_engine.shutdown()

    log.info("ULTRON online (assistant, voice, vision, memory, sentinel, reminders).")
    if remote_server is not None:
        remote_server.start()
    if args.show_hud:
        ui.show_hud()
    scheduler.start()
    if not args.no_sentinel:
        sentinel.start()
    clap_listener.start()

    if not args.no_greeting:
        def _greet() -> None:
            threading.Event().wait(1.5)  # let the UI come up first
            greeting = startup_greeting(pending_reminders=len(scheduler.pending()))
            ui.hud_message("ultron", greeting)
            voice_engine.speak(greeting)

        threading.Thread(target=_greet, name="ultron-greeting", daemon=True).start()

    try:
        ui.start(on_exit=shutdown)
    finally:
        shutdown()


if __name__ == "__main__":
    main()
