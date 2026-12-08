"""Private JSON-lines bridge between Electron and the existing ULTRON engine."""
from __future__ import annotations
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
OUTPUT_LOCK = threading.Lock()
MAX_LINE = 64 * 1024


def parse_request(raw: str) -> dict[str, Any]:
    if len(raw.encode("utf-8", errors="ignore")) > MAX_LINE:
        raise ValueError("Request exceeds the allowed size.")
    message = json.loads(raw)
    if not isinstance(message, dict):
        raise ValueError("Request must be a JSON object.")
    return message

def emit(kind: str, payload: dict[str, Any] | None = None) -> None:
    with OUTPUT_LOCK:
        sys.stdout.write(json.dumps({"type": kind, "payload": payload or {}}, ensure_ascii=False) + "\n")
        sys.stdout.flush()

class DesktopRuntime:
    def __init__(self) -> None:
        from core.config import load_dotenv
        load_dotenv()
        os.environ["ULTRON_MAX_SPEND"] = "0"
        from core.assistant import UltronAssistant
        from core.chat_llm import ChatLLM
        from core.model_router import ModelRouter
        from core.orchestrator import build_ultron_graph
        from core.scheduler import ReminderScheduler
        from core.sentinel import Sentinel
        from memory.store import UltronMemoryStore
        from tools.screen_vision import analyze_screen
        from tools.skills_manager import SkillsManager
        from tools.system_tools import build_tools
        from tools.workspace_writer import WorkspaceWriter
        from voice.tts_engine import UltronVoiceEngine

        self.memory = UltronMemoryStore()
        self.voice = UltronVoiceEngine()
        self.sentinel = Sentinel(on_alert=lambda a: emit("alert", {"severity": getattr(a, "severity", "info"), "message": getattr(a, "message", "System alert")}))
        self.scheduler = ReminderScheduler(on_fire=lambda r: emit("reminder", {"text": getattr(r, "text", "Reminder"), "kind": getattr(r, "kind", "reminder")}))
        self.skills = SkillsManager("skills")
        self.writer = WorkspaceWriter()
        self.router = ModelRouter()
        self.graph = build_ultron_graph(self.router, writer=self.writer, skills_manager=self.skills, memory_store=self.memory, voice_engine=None)
        self.latest_workspace: Path | None = None
        self._voice_lock = threading.Lock()
        self._whisper_model = None
        self.live_session = None
        self.live_listener = None
        self._closed = False
        self._status_stop = threading.Event()

        def inspect_screen(question: str, mode: str, reuse_last: bool) -> dict[str, Any]:
            return analyze_screen(question=question, mode=mode, reuse_last=reuse_last)
        def start_mission(request: str, url: str) -> None:
            threading.Thread(target=self._run_mission, args=(request, url), name="ultron-mission", daemon=True).start()

        self.tools = build_tools(self.memory, self.scheduler, self.sentinel, inspect_screen=inspect_screen,
                                 start_mission=start_mission, get_latest_workspace=lambda: self.latest_workspace)
        self.assistant = UltronAssistant(memory=self.memory, tools=self.tools, llm=ChatLLM(), voice=self.voice,
                                         scheduler=self.scheduler, sentinel=self.sentinel,
                                         auto_confirm=lambda: False, speak_text_replies=False)
        self.scheduler.start()
        self.sentinel.start()
        self._status_thread = threading.Thread(target=self._status_loop, name="ultron-desktop-status", daemon=True)
        self._status_thread.start()
        emit("ready", {"name":"ULTRON","state":"online","model_policy":"verified-free-cloud-only",
                       "voice_input":"push-to-talk-local-whisper","desktop_control":"approval-gated-disabled-by-default"})

    def _run_mission(self, request: str, url: str) -> None:
        emit("mission", {"state":"started","request":request[:180]})
        try:
            state = {"request":request,"target_url":url,"project_dir":"",
                     "skills_context":self.skills.load_skills_context(),
                     "memory_context":self.memory.format_context_for_prompt(request),
                     "screen_context":"","include_screen":False,"scout_brief":"","architecture_plan":"",
                     "code_blueprint":"","security_audit":"","security_scan_summary":"",
                     "has_blocking_security":False,"security_loop_count":0,
                     "max_security_loops":int(os.getenv("MAX_SECURITY_LOOPS","2")),
                     "test_summary":"","client_package":"","written_files":[]}
            result = self.graph.invoke(state)
            project = str(result.get("project_dir",""))
            self.latest_workspace = Path(project) if project else None
            emit("mission", {"state":"completed","project_dir":project,"written_files":result.get("written_files",[]),
                             "security_blocking":bool(result.get("has_blocking_security")),
                             "summary":str(result.get("client_package",""))[:5000]})
        except Exception as exc:
            emit("mission", {"state":"failed","error":type(exc).__name__})

    def _status_loop(self) -> None:
        while not self._status_stop.wait(5.0):
            try:
                emit("status", self.status())
            except Exception:
                emit("diagnostic", {"message": "System telemetry is temporarily unavailable."})

    def status(self) -> dict[str, Any]:
        sample = self.sentinel.snapshot()
        return {"state":"online","cpu_percent":getattr(sample,"cpu_percent",None),
                "ram_percent":getattr(sample,"mem_percent",None),"disk_percent":getattr(sample,"disk_percent",None),
                "sentinel":self.sentinel.enabled,"pending_reminders":len(self.scheduler.pending()),
                "model_policy":"verified-free-cloud-only","spend_limit":0}

    def handle(self, message: dict[str, Any]) -> None:
        command, data = message.get("command"), message.get("payload") or {}
        if not isinstance(data, dict):
            raise ValueError("payload must be an object")
        if command == "chat.send":
            text = str(data.get("text","")).strip()
            if not text or len(text)>12000: raise ValueError("Message is empty or too long.")
            source = "voice" if data.get("source") == "voice" else "text"
            reply = self.assistant.handle(text, source=source)
            emit("chat.reply", {"text":reply.text,"intent":reply.intent,"handled_by":reply.handled_by,
                                "expects_reply":reply.expects_reply,"silent":reply.silent})
        elif command == "status.get":
            emit("status", self.status())
        elif command == "memory.list":
            kind = data.get("kind")
            if kind not in (None,"workspace","tech_stack","security_pattern","user_fact"): raise ValueError("Unsupported memory category.")
            emit("memory.list", {"items":self.memory.list_memories(kind=kind,limit=100)})
        elif command == "memory.remember":
            title, content = str(data.get("title","")).strip()[:200], str(data.get("content","")).strip()[:8000]
            if not content: raise ValueError("Memory content is required.")
            item_id = self.memory.add_memory(kind="user_fact",title=title or content[:80],content=content,tags=["desktop"])
            emit("memory.saved", {"id":item_id})
        elif command == "memory.delete":
            if data.get("confirm") is not True:
                raise PermissionError("Memory deletion requires explicit confirmation.")
            item_id = int(data.get("id",0))
            if item_id<=0: raise ValueError("Invalid memory ID.")
            emit("memory.deleted", {"id":item_id,"deleted":self.memory.delete_memory(item_id)})
        elif command == "screen.inspect":
            if data.get("cloud_consent") is not True:
                raise PermissionError("Screen analysis requires explicit approval to send a screenshot to a free cloud provider.")
            question = str(data.get("question","Describe what is visible on my screen."))[:1000]
            mode = str(data.get("mode","general"))
            if mode not in ("general","debug","ui","security","read"): mode="general"
            from tools.screen_vision import analyze_screen
            result = analyze_screen(question=question,mode=mode,reuse_last=False)
            emit("screen.result", {"analysis":str(result.get("analysis",""))[:8000],
                                   "provider":result.get("provider","unknown"),"elapsed_sec":result.get("elapsed_sec")})
        elif command == "voice.start":
            self.start_voice_capture()
        elif command == "voice.live.start":
            if data.get("cloud_consent") is not True:
                raise PermissionError("Live voice requires explicit approval to stream microphone audio to Google.")
            self.start_live_voice()
        elif command == "voice.live.stop":
            self.stop_live_voice()
        elif command == "sentinel.toggle":
            self.sentinel.set_enabled(data.get("enabled") is True)
            emit("status", self.status())
        elif command == "app.shutdown":
            self.close()
        else:
            raise ValueError("Unsupported desktop command.")

    def start_live_voice(self) -> None:
        if self.live_session is not None and self.live_session.is_running:
            emit("voice.live.status", {"state":"active","message":"Gemini Live is already running."})
            return
        from core.live_session import LiveVoiceSession
        from triggers.clap_listener import DoubleClapListener

        self.live_session = LiveVoiceSession(
            on_text=lambda speaker, text: emit("voice.live.text", {"speaker":speaker,"text":text}),
            on_status=lambda message: emit("voice.live.status", {"state":"idle" if "is off" in message.lower() else ("active" if "connected" in message.lower() else "info"),"message":message}),
        )
        previous_preload = os.getenv("WHISPER_PRELOAD")
        os.environ["WHISPER_PRELOAD"] = "false"
        try:
            self.live_listener = DoubleClapListener(
                on_double_clap=lambda: self.voice.interrupt(),
                on_transcript=lambda text: emit("voice.transcript", {"text":text}),
                on_status=lambda message: emit("voice.live.status", {"state":"info","message":message}),
                is_speaking=lambda: self.voice.is_speaking,
                on_live_audio=self.live_session.push_audio,
            )
        finally:
            if previous_preload is None:
                os.environ.pop("WHISPER_PRELOAD", None)
            else:
                os.environ["WHISPER_PRELOAD"] = previous_preload
        self.live_listener.start()
        if not self.live_listener.set_live_mode(True):
            self.live_listener.stop()
            self.live_listener = None
            self.live_session = None
            raise RuntimeError("Microphone is busy, muted, or unavailable.")
        previous_consent = os.getenv("ULTRON_CLOUD_CONSENT")
        os.environ["ULTRON_CLOUD_CONSENT"] = "true"
        try:
            started = self.live_session.start()
        finally:
            if previous_consent is None:
                os.environ.pop("ULTRON_CLOUD_CONSENT", None)
            else:
                os.environ["ULTRON_CLOUD_CONSENT"] = previous_consent
        if not started:
            self.live_listener.set_live_mode(False)
            self.live_listener.stop()
            self.live_listener = None
            self.live_session = None
            raise RuntimeError("Gemini Live is unavailable. Verify the key, free-model allowlist, privacy mode and quota.")
        emit("voice.live.status", {"state":"connecting","message":"Live voice requested. Audio streams to Google while this mode is active; use headphones for echo control."})

    def stop_live_voice(self) -> None:
        listener, self.live_listener = self.live_listener, None
        session, self.live_session = self.live_session, None
        if listener is not None:
            try:
                listener.set_live_mode(False)
                listener.stop()
            except Exception:
                pass
        if session is not None:
            try:
                session.stop()
            except Exception:
                pass
        emit("voice.live.status", {"state":"idle","message":"Gemini Live stopped; microphone stream closed."})

    def start_voice_capture(self) -> None:
        if not self._voice_lock.acquire(blocking=False): raise RuntimeError("Voice capture is already running.")
        def capture() -> None:
            try:
                import numpy as np
                import sounddevice as sd
                from faster_whisper import WhisperModel
                emit("voice.status", {"state":"listening","message":"Listening for up to 6 seconds…"})
                audio = sd.rec(int(6*16000),samplerate=16000,channels=1,dtype="float32")
                sd.wait()
                if self._whisper_model is None:
                    self._whisper_model = WhisperModel(os.getenv("ULTRON_WHISPER_MODEL","base"),device="cpu",compute_type="int8")
                segments,_ = self._whisper_model.transcribe(np.asarray(audio).reshape(-1),vad_filter=True)
                transcript = " ".join(s.text.strip() for s in segments).strip()
                if transcript:
                    emit("voice.transcript", {"text":transcript})
                    self.handle({"command":"chat.send","payload":{"text":transcript,"source":"voice"}})
                else: emit("voice.status", {"state":"idle","message":"I did not catch that. Try again."})
            except Exception as exc:
                emit("voice.status", {"state":"error","message":"Voice input unavailable ("+type(exc).__name__+")."})
            finally: self._voice_lock.release()
        threading.Thread(target=capture,name="ultron-push-to-talk",daemon=True).start()

    def close(self) -> None:
        if self._closed: return
        self._closed=True
        self._status_stop.set()
        try:
            self.stop_live_voice()
            self.tools.shutdown(); self.assistant.shutdown(); self.scheduler.stop(); self.sentinel.stop(); self.voice.shutdown()
        finally: emit("shutdown", {"state":"stopped"})

def main() -> None:
    runtime = None
    try:
        runtime = DesktopRuntime()
        for raw in sys.stdin:
            try:
                runtime.handle(parse_request(raw))
            except Exception as exc:
                emit("error", {"message":str(exc)[:500],"kind":type(exc).__name__})
    except Exception as exc:
        emit("fatal", {"message":"ULTRON engine failed to start ("+type(exc).__name__+")."})
    finally:
        if runtime is not None: runtime.close()

if __name__ == "__main__":
    main()
