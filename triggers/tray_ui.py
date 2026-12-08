import json
import os
import platform
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext
from pathlib import Path
from typing import Any, Callable, Literal
from PIL import Image, ImageDraw
import pystray

from triggers.hud import AssistantHUD

PreferenceKind = Literal["tech_stack", "security_pattern"]
MemoryFilterKind = Literal["all", "workspace", "tech_stack", "security_pattern", "user_fact"]


def _create_ultron_icon(size: int = 64) -> Image.Image:
    img = Image.new("RGBA", (size, size), (15, 23, 42, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse((6, 6, size - 6, size - 6), outline=(239, 68, 68, 255), width=4)
    draw.polygon([(32, 16), (48, 34), (32, 48), (16, 34)], fill=(56, 189, 248, 255))
    return img


def _open_folder_in_os(folder: Path) -> str:
    if not folder.exists() or not folder.is_dir():
        return f"Workspace folder does not exist yet: {folder}"

    system = platform.system()
    try:
        if system == "Windows":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        elif system == "Darwin":
            subprocess.Popen(["open", str(folder)])
        else:
            subprocess.Popen(["xdg-open", str(folder)])
        return ""
    except Exception as exc:
        return f"Could not open folder: {exc}"


class UltronDesktopUI:
    def __init__(
        self,
        on_submit_mission: Callable[[str, str], dict],
        on_sync_skills: Callable[[], dict] | None = None,
        get_latest_workspace: Callable[[], Path | None] | None = None,
        on_save_preference: Callable[[PreferenceKind, str, str, list[str]], int] | None = None,
        on_list_memories: Callable[[MemoryFilterKind], list[dict[str, Any]]] | None = None,
        on_update_memory: Callable[[int, str, str, list[str]], bool] | None = None,
        on_delete_memory: Callable[[int], bool] | None = None,
        on_export_memories: Callable[[MemoryFilterKind], str] | None = None,
        on_import_memories: Callable[[str], dict[str, Any]] | None = None,
        on_inspect_screen: Callable[[str, bool], str] | None = None,
        on_silence_voice: Callable[[], None] | None = None,
        on_hud_message: Callable[[str], None] | None = None,
        on_listen_now: Callable[[], None] | None = None,
        on_briefing: Callable[[], None] | None = None,
        on_toggle_sentinel: Callable[[bool], None] | None = None,
        on_toggle_mute_mic: Callable[[bool], None] | None = None,
        on_toggle_live_voice: Callable[[bool], None] | None = None,
        is_live_voice_active: Callable[[], bool] | None = None,
        get_telemetry: Callable[[], dict[str, Any]] | None = None,
        on_emergency_stop: Callable[[], None] | None = None,
        on_pair_phone: Callable[[], dict[str, Any]] | None = None,
        on_revoke_phones: Callable[[], int] | None = None,
    ) -> None:
        self.on_submit_mission = on_submit_mission
        self.on_sync_skills = on_sync_skills
        self.get_latest_workspace = get_latest_workspace
        self.on_save_preference = on_save_preference
        self.on_list_memories = on_list_memories
        self.on_update_memory = on_update_memory
        self.on_delete_memory = on_delete_memory
        self.on_export_memories = on_export_memories
        self.on_import_memories = on_import_memories
        self.on_inspect_screen = on_inspect_screen
        self.on_silence_voice = on_silence_voice
        self.on_hud_message = on_hud_message
        self.on_listen_now = on_listen_now
        self.on_briefing = on_briefing
        self.on_toggle_sentinel = on_toggle_sentinel
        self.on_toggle_mute_mic = on_toggle_mute_mic
        self.on_toggle_live_voice = on_toggle_live_voice
        self.is_live_voice_active = is_live_voice_active or (lambda: False)
        self.get_telemetry = get_telemetry
        self.on_emergency_stop = on_emergency_stop
        self.on_pair_phone = on_pair_phone
        self.on_revoke_phones = on_revoke_phones

        self._ui_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._tray: pystray.Icon | None = None
        self._root: tk.Tk | None = None
        self._req_entry: tk.Entry | None = None
        self._status_var: tk.StringVar | None = None
        self._run_handler: Callable[[], None] | None = None
        self._url_entry: tk.Entry | None = None
        self._hud: AssistantHUD | None = None
        self._mission_busy = False

    # ---- thread-safe entry points (callable from any thread) -------------------------------
    def _ui_call(self, fn: Callable[[], Any]) -> None:
        """Run ``fn`` on the Tk thread. Tkinter must never be touched from worker threads."""
        self._ui_queue.put(("CALL", fn))

    def wake(self) -> None:
        if os.getenv("ULTRON_WAKE_OPENS", "hud").strip().lower() == "mission":
            self._ui_queue.put(("OPEN_WINDOW", ""))
        else:
            self._ui_queue.put(("OPEN_HUD", ""))

    def show_hud(self) -> None:
        self._ui_queue.put(("OPEN_HUD", ""))

    def hud_message(self, role: str, text: str) -> None:
        self._ui_queue.put(("HUD_MSG", (role, text)))

    def hud_approval(self, action: str | None) -> None:
        self._ui_queue.put(("HUD_APPROVAL", action or ""))

    def hud_state(self, state: str) -> None:
        self._ui_queue.put(("HUD_STATE", state))

    def hud_sentinel(self, enabled: bool) -> None:
        self._ui_queue.put(("HUD_SENTINEL", enabled))

    def auto_run_enabled(self) -> bool:
        # Kept for callers from older builds; risky actions now require one-shot approval.
        return False

    def start_mission(self, request_text: str, target_url: str = "") -> None:
        """Fill the request form and launch the pipeline (used by the voice assistant)."""
        self._ui_queue.put(("RUN_MISSION", (request_text, target_url)))

    def open_preference_dialog(self) -> None:
        self._ui_queue.put(("OPEN_PREF_DIALOG", ""))

    def open_memories_dialog(self) -> None:
        self._ui_queue.put(("OPEN_MEMORIES_DIALOG", ""))

    def set_request_text(self, text: str) -> None:
        self._ui_queue.put(("SET_REQUEST", text))

    def set_status(self, status: str) -> None:
        self._ui_queue.put(("STATUS", status))

    def _toggle_live_voice(self) -> None:
        if self.on_toggle_live_voice is None:
            return
        if self.is_live_voice_active():
            self.on_toggle_live_voice(False)
            return
        approved = messagebox.askyesno(
            "Start Gemini Live?",
            "While Live mode is on, ULTRON streams microphone audio to Google Gemini for real-time conversation. "
            "Google says data sent on the Gemini API free tier may be used to improve its products. "
            "ULTRON will not send saved memories or screen captures in this mode. Start Live voice?",
            parent=self._hud._win if self._hud is not None else self._root,
        )
        if approved:
            self.on_toggle_live_voice(True)

    def notify(self, title: str, message: str) -> None:
        if self._tray is not None:
            try:
                self._tray.notify(message[:200], title=title[:64])
            except Exception:
                pass
        self._ui_queue.put(("INFO", f"{title}\n\n{message}"))

    def _trigger_revoke_phones(self) -> None:
        if self.on_revoke_phones is None:
            self.set_status("Remote phone access is not enabled.")
            return
        count = self.on_revoke_phones()
        self.set_status(f"Disconnected {count} paired phone(s).")
        self.notify("ULTRON Remote", f"Disconnected {count} paired phone(s).")

    def _show_pair_phone_modal(self) -> None:
        if self._root is None:
            return
        if self.on_pair_phone is None:
            messagebox.showinfo(
                "Pair Phone (Remote PWA)",
                "Remote phone access is currently disabled.\n\n"
                "Set ULTRON_REMOTE_ENABLED=true in your .env (or start with --remote) to enable it.",
                parent=self._root,
            )
            return

        info = self.on_pair_phone()
        win = tk.Toplevel(self._root)
        win.title("ULTRON — Pair Phone (Private Remote PWA)")
        win.geometry("520x320")
        win.transient(self._root)

        tk.Label(win, text="One-Time Phone Pairing", font=("Segoe UI", 12, "bold")).pack(
            anchor="w", padx=16, pady=(14, 4)
        )
        tk.Label(
            win,
            text=f"Expires in {info.get('expires_in_sec', 180)}s. Keep this code private.",
            font=("Segoe UI", 9, "italic"),
        ).pack(anchor="w", padx=16, pady=(0, 8))

        code_val = str(info.get("code", ""))
        tk.Label(win, text=f"Pairing Code:  {code_val}", font=("Consolas", 16, "bold"), fg="#0f766e").pack(
            anchor="w", padx=16, pady=(4, 8)
        )

        urls = info.get("urls") or []
        urls_text = "\n".join(urls) if urls else "No reachable URL detected"
        tk.Label(win, text="Open on your phone (same Wi-Fi / Tailscale / VPN):", font=("Segoe UI", 9, "bold")).pack(
            anchor="w", padx=16
        )
        url_box = tk.Text(win, height=3, font=("Consolas", 9), wrap="word")
        url_box.pack(fill="x", padx=16, pady=(4, 8))
        url_box.insert("1.0", urls_text)
        url_box.configure(state="disabled")

        tk.Label(
            win,
            text="Note: On first visit, accept the self-signed HTTPS certificate, then tap 'Add to Home Screen' to install the PWA.",
            font=("Segoe UI", 8),
            wraplength=480,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 10))

        btn_row = tk.Frame(win)
        btn_row.pack(fill="x", padx=16, pady=(0, 12))

        def _copy_link() -> None:
            link = str(info.get("pair_link") or (urls[0] if urls else ""))
            win.clipboard_clear()
            win.clipboard_append(link)
            self.set_status("Copied phone pairing link to clipboard.")

        tk.Button(btn_row, text="Copy Pairing Link", command=_copy_link, font=("Segoe UI", 9, "bold")).pack(side="left")
        tk.Button(btn_row, text="Close", command=win.destroy, font=("Segoe UI", 9)).pack(side="right")

    def _custom_presets_path(self) -> Path:
        root_dir = Path(__file__).resolve().parent.parent
        return root_dir / "presets" / "custom_presets.json"

    def _load_custom_presets(self) -> dict[str, dict[str, Any]]:
        path = self._custom_presets_path()
        if not path.exists() or not path.is_file():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            entries = raw.get("presets", raw) if isinstance(raw, dict) else raw
            if not isinstance(entries, dict):
                return {}
            loaded: dict[str, dict[str, Any]] = {}
            for key, item in entries.items():
                if not isinstance(item, dict):
                    continue
                kind_val = "security_pattern" if str(item.get("kind", "")).strip() == "security_pattern" else "tech_stack"
                title_val = str(item.get("title") or key).strip()
                tags_val = str(item.get("tags") or "").strip()
                content_val = str(item.get("content") or "").strip()
                if title_val and content_val:
                    label = str(key).strip() or f"Custom: {title_val}"
                    loaded[label] = {
                        "kind": kind_val,
                        "title": title_val,
                        "tags": tags_val,
                        "content": content_val,
                    }
            return loaded
        except Exception:
            return {}

    def _save_custom_preset(self, label: str, preset_data: dict[str, Any]) -> Path:
        existing = self._load_custom_presets()
        existing[label] = preset_data
        path = self._custom_presets_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": "ultron.custom_presets.v1",
            "presets": existing,
        }
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    def _delete_custom_preset(self, label: str) -> bool:
        existing = self._load_custom_presets()
        if label not in existing:
            return False
        del existing[label]
        path = self._custom_presets_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": "ultron.custom_presets.v1",
            "presets": existing,
        }
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return True

    def _trigger_sync_skills(self) -> None:
        if self.on_sync_skills is None:
            self.notify("Ultron Skills", "No skills sync handler configured.")
            return

        def _worker() -> None:
            try:
                status = self.on_sync_skills()  # type: ignore[misc]
                msg = (
                    f"Git Sync: {status.get('git_sync', 'n/a')}\n"
                    f"Skills Loaded: {status.get('skills_count', 0)}\n"
                    f"Updated At: {status.get('updated_at', '')}"
                )
                self.notify("Ultron Skills Synced", msg)
            except Exception as exc:
                self.notify("Ultron Skills Sync Failed", str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _trigger_open_latest_workspace(self) -> None:
        target: Path | None = None
        if self.get_latest_workspace is not None:
            try:
                target = self.get_latest_workspace()
            except Exception as exc:
                self.notify("Open Workspace", f"Failed to locate latest workspace: {exc}")
                return

        if target is None:
            self.notify("Open Workspace", "No generated project workspace found yet.")
            return

        err = _open_folder_in_os(target)
        if err:
            self.notify("Open Workspace", err)

    def _open_prompt_window(self) -> None:
        if self._root is None:
            return
        self._root.deiconify()
        self._root.lift()
        self._root.focus_force()

    def _show_preference_modal(self) -> None:
        if self._root is None:
            return
        self._open_prompt_window()

        if self.on_save_preference is None:
            messagebox.showwarning("Ultron Memory", "Memory store handler is not configured.", parent=self._root)
            return

        built_in_presets: dict[str, dict[str, Any]] = {
            "Web: Next.js + TypeScript + Tailwind": {
                "kind": "tech_stack",
                "title": "Next.js + TypeScript + Tailwind Web Stack",
                "tags": "nextjs, typescript, tailwind, react, app-router",
                "content": (
                    "Use Next.js with TypeScript and Tailwind CSS. Keep UI components modular, "
                    "enforce strict TypeScript types, validate client/server forms cleanly, and "
                    "avoid exposing secrets in NEXT_PUBLIC_ environment variables."
                ),
            },
            "API: FastAPI + SQLAlchemy + PostgreSQL": {
                "kind": "tech_stack",
                "title": "FastAPI + SQLAlchemy + PostgreSQL API Stack",
                "tags": "fastapi, python, sqlalchemy, postgresql, pydantic",
                "content": (
                    "Build REST/JSON APIs with FastAPI, Pydantic v2 schemas, SQLAlchemy ORM, and "
                    "PostgreSQL. Separate routers, services, and repositories; use parameterized "
                    "queries and return consistent error payloads."
                ),
            },
            "Security: OWASP API, Auth & Headers Baseline": {
                "kind": "security_pattern",
                "title": "OWASP Auth, RBAC & Security Headers Baseline",
                "tags": "security, owasp, auth, rbac, cors, csp",
                "content": (
                    "Enforce authentication and role-based access control (RBAC) on protected routes, "
                    "prevent IDOR/object-level authorization bugs, validate all inputs, restrict CORS "
                    "origins explicitly, set security headers (CSP, HSTS, X-Content-Type-Options), "
                    "and rate-limit sensitive endpoints."
                ),
            },
            "Security: Secrets, SQLi & SSRF Guardrails": {
                "kind": "security_pattern",
                "title": "Secrets Hygiene, Injection & SSRF Guardrails",
                "tags": "security, secrets, sqli, ssrf, sanitization",
                "content": (
                    "Never hardcode API keys, tokens, or credentials; load via environment variables "
                    "and scan with secret detectors. Use ORM/parameterized queries to prevent SQL "
                    "injection, escape HTML output against XSS, and validate/allowlist outbound URLs "
                    "to prevent SSRF."
                ),
            },
        }

        custom_presets: dict[str, dict[str, Any]] = self._load_custom_presets()
        presets: dict[str, dict[str, Any]] = {**built_in_presets, **custom_presets}

        modal = tk.Toplevel(self._root)
        modal.title("Ultron Memory — Remember Stack / Security Preference")
        modal.geometry("620x440")
        modal.transient(self._root)
        modal.grab_set()

        preset_row = tk.Frame(modal)
        preset_row.pack(fill="x", padx=14, pady=(12, 4))
        tk.Label(preset_row, text="Load Preset:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))

        preset_names = list(presets.keys())
        preset_var = tk.StringVar(modal, value=preset_names[0] if preset_names else "")
        preset_menu = tk.OptionMenu(preset_row, preset_var, *(preset_names or [""]))
        preset_menu.config(font=("Segoe UI", 9))
        preset_menu.pack(side="left", fill="x", expand=True)

        tk.Label(modal, text="Memory Category:", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=14, pady=(8, 2))
        kind_var = tk.StringVar(modal, value="tech_stack")
        radio_row = tk.Frame(modal)
        radio_row.pack(anchor="w", padx=14)
        tk.Radiobutton(
            radio_row,
            text="Preferred Tech Stack / Framework / DB",
            variable=kind_var,
            value="tech_stack",
            font=("Segoe UI", 9),
        ).pack(side="left", padx=(0, 14))
        tk.Radiobutton(
            radio_row,
            text="Security Rule / Hardening Standard",
            variable=kind_var,
            value="security_pattern",
            font=("Segoe UI", 9),
        ).pack(side="left")

        tk.Label(modal, text="Preference Title:", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=14, pady=(8, 2))
        title_entry = tk.Entry(modal, font=("Segoe UI", 10))
        title_entry.pack(fill="x", padx=14)

        tk.Label(modal, text="Tags (comma-separated):", font=("Segoe UI", 10, "bold")).pack(
            anchor="w", padx=14, pady=(8, 2)
        )
        tags_entry = tk.Entry(modal, font=("Segoe UI", 10))
        tags_entry.pack(fill="x", padx=14)

        tk.Label(modal, text="Details & Rules:", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=14, pady=(8, 2))
        details_box = scrolledtext.ScrolledText(modal, wrap=tk.WORD, font=("Segoe UI", 9), height=7)
        details_box.pack(fill="both", expand=True, padx=14)

        def _rebuild_preset_menu(select_label: str | None = None) -> None:
            menu = preset_menu["menu"]
            menu.delete(0, "end")
            names = list(presets.keys())
            for name in names:
                menu.add_command(
                    label=name,
                    command=lambda val=name: (preset_var.set(val), _apply_preset(val)),
                )
            chosen = select_label if (select_label and select_label in presets) else (names[0] if names else "")
            if chosen:
                preset_var.set(chosen)

        def _apply_preset(selected_name: str | None = None) -> None:
            key = (selected_name or preset_var.get()).strip()
            tpl = presets.get(key)
            if not tpl:
                return
            kind_var.set(str(tpl["kind"]))
            title_entry.delete(0, tk.END)
            title_entry.insert(0, str(tpl["title"]))
            tags_entry.delete(0, tk.END)
            tags_entry.insert(0, str(tpl["tags"]))
            details_box.delete("1.0", tk.END)
            details_box.insert(tk.END, str(tpl["content"]))

        def _handle_clear_form() -> None:
            title_entry.delete(0, tk.END)
            tags_entry.delete(0, tk.END)
            details_box.delete("1.0", tk.END)
            title_entry.focus_set()

        def _handle_delete_custom_preset() -> None:
            selected = preset_var.get().strip()
            if not selected or selected not in custom_presets:
                messagebox.showinfo(
                    "Built-in Preset",
                    "Only saved custom presets can be deleted from presets/custom_presets.json.",
                    parent=modal,
                )
                return

            confirm = messagebox.askyesno(
                "Delete Custom Preset",
                f"Remove custom preset '{selected}' from presets/custom_presets.json?",
                parent=modal,
            )
            if not confirm:
                return

            try:
                removed = self._delete_custom_preset(selected)
                if not removed:
                    messagebox.showwarning("Not Found", f"Custom preset '{selected}' was not found.", parent=modal)
                    return
                custom_presets.pop(selected, None)
                presets.pop(selected, None)
                remaining_names = list(presets.keys())
                next_label = remaining_names[0] if remaining_names else None
                _rebuild_preset_menu(select_label=next_label)
                if next_label:
                    _apply_preset(next_label)
                self.set_status(f"Deleted custom preset '{selected}'")
                messagebox.showinfo("Custom Preset Deleted", f"Removed '{selected}'.", parent=modal)
            except Exception as exc:
                self.set_status(f"Failed to delete custom preset: {exc}")
                messagebox.showerror("Delete Error", str(exc), parent=modal)

        tk.Button(
            preset_row,
            text="Apply Preset",
            command=lambda: _apply_preset(),
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left", padx=(6, 0))

        tk.Button(
            preset_row,
            text="Delete Custom Preset",
            command=_handle_delete_custom_preset,
            font=("Segoe UI", 9),
        ).pack(side="left", padx=(6, 0))

        _rebuild_preset_menu(preset_names[0] if preset_names else None)
        _apply_preset(preset_names[0] if preset_names else None)

        def _handle_save_custom_preset() -> None:
            raw_kind = kind_var.get().strip()
            kind: PreferenceKind = "security_pattern" if raw_kind == "security_pattern" else "tech_stack"
            title = title_entry.get().strip()
            content = details_box.get("1.0", tk.END).strip()
            tags_text = ", ".join([t.strip() for t in tags_entry.get().split(",") if t.strip()])

            if not title or not content:
                messagebox.showwarning(
                    "Missing Fields",
                    "Enter a title and details before saving a custom preset.",
                    parent=modal,
                )
                return

            preset_label = title if title.lower().startswith("custom:") else f"Custom: {title}"
            entry = {
                "kind": kind,
                "title": title,
                "tags": tags_text,
                "content": content,
            }

            try:
                saved_path = self._save_custom_preset(preset_label, entry)
                custom_presets[preset_label] = entry
                presets[preset_label] = entry
                _rebuild_preset_menu(select_label=preset_label)
                self.set_status(f"Saved custom preset '{preset_label}'")
                messagebox.showinfo(
                    "Custom Preset Saved",
                    f"Saved '{preset_label}' to:\n{saved_path}",
                    parent=modal,
                )
            except Exception as exc:
                self.set_status(f"Failed to save custom preset: {exc}")
                messagebox.showerror("Preset Error", str(exc), parent=modal)

        def _save_and_close() -> None:
            raw_kind = kind_var.get().strip()
            kind: PreferenceKind = "security_pattern" if raw_kind == "security_pattern" else "tech_stack"
            title = title_entry.get().strip()
            content = details_box.get("1.0", tk.END).strip()
            tags = [t.strip() for t in tags_entry.get().split(",") if t.strip()]

            if not title or not content:
                messagebox.showwarning("Missing Fields", "Please enter both a title and preference details.", parent=modal)
                return

            save_btn.config(state="disabled")
            self.set_status("Saving preference to Ultron SQLite memory...")

            def _worker() -> None:
                try:
                    mem_id = self.on_save_preference(kind, title, content, tags)  # type: ignore[misc]
                    self.set_status(f"Saved preference #{mem_id}: {title}")
                    self._ui_call(
                        lambda: (
                            modal.destroy(),
                            messagebox.showinfo(
                                "Preference Saved",
                                f"Stored '{title}' ({kind}) in Ultron memory (ID #{mem_id}).",
                                parent=self._root,
                            ),
                        )
                    )
                except Exception as exc:
                    err_text = str(exc)
                    self.set_status(f"Failed to save preference: {err_text}")
                    self._ui_call(
                        lambda: (
                            save_btn.config(state="normal"),
                            messagebox.showerror("Save Error", err_text, parent=modal),
                        )
                    )

            threading.Thread(target=_worker, daemon=True).start()

        btn_row = tk.Frame(modal)
        btn_row.pack(fill="x", padx=14, pady=12)

        tk.Button(
            btn_row,
            text="Save as Custom Preset",
            command=_handle_save_custom_preset,
            font=("Segoe UI", 9),
        ).pack(side="left")

        tk.Button(
            btn_row,
            text="Clear Form",
            command=_handle_clear_form,
            font=("Segoe UI", 9),
        ).pack(side="left", padx=(6, 0))

        tk.Button(btn_row, text="Cancel", command=modal.destroy, font=("Segoe UI", 9)).pack(side="right", padx=(6, 0))
        save_btn = tk.Button(
            btn_row,
            text="Save to Ultron Memory",
            command=_save_and_close,
            font=("Segoe UI", 9, "bold"),
        )
        save_btn.pack(side="right")
        title_entry.focus_set()

    def _show_memories_modal(self) -> None:
        if self._root is None:
            return
        self._open_prompt_window()

        if self.on_list_memories is None or self.on_delete_memory is None:
            messagebox.showwarning("Ultron Memory", "Memory viewer/delete handlers are not configured.", parent=self._root)
            return

        win = tk.Toplevel(self._root)
        win.title("Ultron Memory — Stored Stack Preferences & Past Projects")
        win.geometry("820x540")
        win.transient(self._root)

        filter_var = tk.StringVar(win, value="all")
        search_var = tk.StringVar(win, value="")
        all_rows_cache: list[dict[str, Any]] = []
        items_by_index: list[dict[str, Any]] = []

        top_bar = tk.Frame(win)
        top_bar.pack(fill="x", padx=14, pady=(12, 4))
        tk.Label(top_bar, text="Category:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))

        for label, val in (
            ("All", "all"),
            ("Stack Preferences", "tech_stack"),
            ("Security Rules", "security_pattern"),
            ("Past Projects", "workspace"),
            ("Personal Facts", "user_fact"),
        ):
            tk.Radiobutton(
                top_bar,
                text=label,
                variable=filter_var,
                value=val,
                font=("Segoe UI", 9),
                command=lambda: _fetch_from_store(),
            ).pack(side="left", padx=(0, 10))

        refresh_btn = tk.Button(top_bar, text="Refresh", font=("Segoe UI", 9))
        refresh_btn.pack(side="right")

        search_bar = tk.Frame(win)
        search_bar.pack(fill="x", padx=14, pady=(4, 8))
        tk.Label(search_bar, text="Search (keyword / tag):", font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=(0, 8)
        )
        search_entry = tk.Entry(search_bar, textvariable=search_var, font=("Segoe UI", 9))
        search_entry.pack(side="left", fill="x", expand=True)

        def _clear_search() -> None:
            search_var.set("")
            search_entry.focus_set()

        tk.Button(search_bar, text="Clear", command=_clear_search, font=("Segoe UI", 9)).pack(
            side="left", padx=(6, 0)
        )

        list_frame = tk.Frame(win)
        list_frame.pack(fill="both", expand=True, padx=14, pady=(0, 6))

        scrollbar = tk.Scrollbar(list_frame)
        scrollbar.pack(side="right", fill="y")

        listbox = tk.Listbox(
            list_frame,
            font=("Consolas", 9),
            height=11,
            yscrollcommand=scrollbar.set,
            exportselection=False,
        )
        listbox.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=listbox.yview)

        tk.Label(win, text="Selected Memory Details:", font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=14, pady=(2, 2))
        detail_box = scrolledtext.ScrolledText(win, wrap=tk.WORD, font=("Consolas", 9), height=8, state="disabled")
        detail_box.pack(fill="both", expand=True, padx=14, pady=(0, 8))

        def _set_detail(text: str) -> None:
            detail_box.config(state="normal")
            detail_box.delete("1.0", tk.END)
            detail_box.insert(tk.END, text)
            detail_box.config(state="disabled")

        def _on_select(_event=None) -> None:
            sel = listbox.curselection()
            if not sel:
                _set_detail("")
                return
            idx = int(sel[0])
            if idx < 0 or idx >= len(items_by_index):
                _set_detail("")
                return
            item = items_by_index[idx]
            tags_str = ", ".join(item.get("tags") or []) or "none"
            proj_str = item.get("project_dir") or "n/a"
            body = (
                f"ID: #{item.get('id')}   |   Category: {item.get('kind')}   |   Updated: {item.get('created_at', '')}\n"
                f"Title: {item.get('title', '')}\n"
                f"Tags: {tags_str}\n"
                f"Workspace: {proj_str}\n"
                f"{'-' * 72}\n"
                f"{item.get('content', '')}"
            )
            _set_detail(body)

        listbox.bind("<<ListboxSelect>>", _on_select)

        def _matches_search(row: dict[str, Any], raw_query: str) -> bool:
            tokens = [t.strip().lower() for t in raw_query.split() if t.strip()]
            if not tokens:
                return True
            tags_text = " ".join(str(t).lower() for t in (row.get("tags") or []))
            haystack = " ".join(
                [
                    str(row.get("id", "")),
                    str(row.get("kind", "")),
                    str(row.get("title", "")),
                    str(row.get("content", "")),
                    str(row.get("project_dir", "")),
                    tags_text,
                ]
            ).lower()
            return all(tok in haystack for tok in tokens)

        def _apply_search_filter(select_id: int | None = None) -> None:
            if not win.winfo_exists():
                return
            query = search_var.get().strip()
            filtered = [r for r in all_rows_cache if _matches_search(r, query)]

            items_by_index.clear()
            items_by_index.extend(filtered)
            listbox.delete(0, tk.END)

            target_idx = 0 if filtered else -1
            for idx, r in enumerate(filtered):
                tags_preview = ", ".join(r.get("tags") or [])
                tag_suffix = f" [{tags_preview}]" if tags_preview else ""
                row_label = f"#{r['id']} [{r['kind']}] {r['title']}{tag_suffix}"
                listbox.insert(tk.END, row_label)
                if select_id is not None and int(r.get("id", -1)) == int(select_id):
                    target_idx = idx

            if target_idx >= 0:
                listbox.selection_set(target_idx)
                listbox.see(target_idx)
                _on_select()
            elif query:
                _set_detail(f"No stored memories match search query '{query}'.")
            else:
                _set_detail("No stored memories match this filter.")

        def _fetch_from_store(select_id: int | None = None) -> None:
            kind_filter: MemoryFilterKind = filter_var.get()  # type: ignore[assignment]
            refresh_btn.config(state="disabled")

            def _worker() -> None:
                try:
                    rows = self.on_list_memories(kind_filter)  # type: ignore[misc]
                except Exception as exc:
                    err_msg = str(exc)
                    rows = []
                    self._ui_call(lambda: messagebox.showerror("Memory Error", err_msg, parent=win))

                def _apply() -> None:
                    if not win.winfo_exists():
                        return
                    refresh_btn.config(state="normal")
                    all_rows_cache.clear()
                    all_rows_cache.extend(rows)
                    _apply_search_filter(select_id=select_id)

                self._ui_call(_apply)

            threading.Thread(target=_worker, daemon=True).start()

        search_var.trace_add("write", lambda *_args: _apply_search_filter())
        search_entry.bind("<KeyRelease>", lambda _event: _apply_search_filter())
        refresh_btn.config(command=lambda: _fetch_from_store())

        def _handle_export_json() -> None:
            if self.on_export_memories is None:
                messagebox.showwarning("Export Unavailable", "Memory export handler is not configured.", parent=win)
                return
            kind_filter: MemoryFilterKind = filter_var.get()  # type: ignore[assignment]
            file_path = filedialog.asksaveasfilename(
                parent=win,
                title="Export Ultron Memories to JSON",
                defaultextension=".json",
                initialfile=f"ultron_memories_{kind_filter}.json",
                filetypes=[("JSON Files", "*.json"), ("All Files", "*.*")],
            )
            if not file_path:
                return

            export_btn.config(state="disabled")
            self.set_status("Exporting Ultron memories to JSON...")

            def _worker() -> None:
                try:
                    json_text = self.on_export_memories(kind_filter)  # type: ignore[misc]
                    Path(file_path).write_text(json_text, encoding="utf-8")

                    def _ok() -> None:
                        if not win.winfo_exists():
                            return
                        export_btn.config(state="normal")
                        self.set_status(f"Exported memories to {Path(file_path).name}")
                        messagebox.showinfo("Export Complete", f"Saved memories backup to:\n{file_path}", parent=win)

                    self._ui_call(_ok)
                except Exception as exc:
                    def _err(exc: Exception = exc) -> None:
                        if not win.winfo_exists():
                            return
                        export_btn.config(state="normal")
                        self.set_status(f"Export failed: {exc}")
                        messagebox.showerror("Export Error", str(exc), parent=win)

                    self._ui_call(_err)

            threading.Thread(target=_worker, daemon=True).start()

        def _handle_import_json() -> None:
            if self.on_import_memories is None:
                messagebox.showwarning("Import Unavailable", "Memory import handler is not configured.", parent=win)
                return
            file_path = filedialog.askopenfilename(
                parent=win,
                title="Import Ultron Memories from JSON",
                filetypes=[("JSON Files", "*.json"), ("All Files", "*.*")],
            )
            if not file_path:
                return

            import_btn.config(state="disabled")
            self.set_status(f"Importing memories from {Path(file_path).name}...")

            def _worker() -> None:
                try:
                    raw_text = Path(file_path).read_text(encoding="utf-8")
                    summary = self.on_import_memories(raw_text)  # type: ignore[misc]
                    imported_cnt = int(summary.get("imported", 0))
                    skipped_cnt = int(summary.get("skipped", 0))

                    def _ok() -> None:
                        if not win.winfo_exists():
                            return
                        import_btn.config(state="normal")
                        self.set_status(f"Imported {imported_cnt} memories ({skipped_cnt} skipped).")
                        _fetch_from_store()
                        messagebox.showinfo(
                            "Import Complete",
                            f"Imported {imported_cnt} memory entries ({skipped_cnt} skipped).",
                            parent=win,
                        )

                    self._ui_call(_ok)
                except Exception as exc:
                    def _err(exc: Exception = exc) -> None:
                        if not win.winfo_exists():
                            return
                        import_btn.config(state="normal")
                        self.set_status(f"Import failed: {exc}")
                        messagebox.showerror("Import Error", str(exc), parent=win)

                    self._ui_call(_err)

            threading.Thread(target=_worker, daemon=True).start()

        def _handle_edit() -> None:
            if self.on_update_memory is None:
                messagebox.showwarning("Edit Unavailable", "Memory update handler is not configured.", parent=win)
                return
            sel = listbox.curselection()
            if not sel:
                messagebox.showinfo("Select Memory", "Select a memory entry to edit.", parent=win)
                return
            idx = int(sel[0])
            if idx < 0 or idx >= len(items_by_index):
                return
            target = items_by_index[idx]
            mem_id = int(target.get("id", 0))
            kind_label = str(target.get("kind", "memory"))

            edit_modal = tk.Toplevel(win)
            edit_modal.title(f"Edit Memory #{mem_id} ({kind_label})")
            edit_modal.geometry("520x370")
            edit_modal.transient(win)
            edit_modal.grab_set()

            tk.Label(edit_modal, text=f"Category: {kind_label} (ID #{mem_id})", font=("Segoe UI", 9, "italic")).pack(
                anchor="w", padx=14, pady=(10, 0)
            )

            tk.Label(edit_modal, text="Title:", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=14, pady=(8, 2))
            title_entry = tk.Entry(edit_modal, font=("Segoe UI", 10))
            title_entry.pack(fill="x", padx=14)
            title_entry.insert(0, str(target.get("title", "")))

            tk.Label(edit_modal, text="Tags (comma-separated):", font=("Segoe UI", 10, "bold")).pack(
                anchor="w", padx=14, pady=(8, 2)
            )
            tags_entry = tk.Entry(edit_modal, font=("Segoe UI", 10))
            tags_entry.pack(fill="x", padx=14)
            tags_entry.insert(0, ", ".join(target.get("tags") or []))

            tk.Label(edit_modal, text="Details & Rules:", font=("Segoe UI", 10, "bold")).pack(
                anchor="w", padx=14, pady=(8, 2)
            )
            content_box = scrolledtext.ScrolledText(edit_modal, wrap=tk.WORD, font=("Segoe UI", 9), height=7)
            content_box.pack(fill="both", expand=True, padx=14)
            content_box.insert(tk.END, str(target.get("content", "")))

            def _save_edit() -> None:
                new_title = title_entry.get().strip()
                new_tags = [t.strip() for t in tags_entry.get().split(",") if t.strip()]
                new_content = content_box.get("1.0", tk.END).strip()

                if not new_title or not new_content:
                    messagebox.showwarning("Missing Fields", "Title and details cannot be empty.", parent=edit_modal)
                    return

                save_edit_btn.config(state="disabled")
                self.set_status(f"Updating memory #{mem_id} in SQLite...")

                def _worker() -> None:
                    try:
                        updated = self.on_update_memory(mem_id, new_title, new_content, new_tags)  # type: ignore[misc]
                    except Exception as exc:
                        err_msg = str(exc)
                        updated = False
                        self._ui_call(lambda: messagebox.showerror("Update Error", err_msg, parent=edit_modal))

                    def _done() -> None:
                        if not edit_modal.winfo_exists():
                            return
                        save_edit_btn.config(state="normal")
                        if updated:
                            self.set_status(f"Updated memory #{mem_id}: {new_title}")
                            edit_modal.destroy()
                            _fetch_from_store(select_id=mem_id)
                        else:
                            messagebox.showwarning(
                                "Not Updated",
                                f"Memory #{mem_id} could not be updated.",
                                parent=edit_modal,
                            )

                    self._ui_call(_done)

                threading.Thread(target=_worker, daemon=True).start()

            modal_btns = tk.Frame(edit_modal)
            modal_btns.pack(fill="x", padx=14, pady=12)
            tk.Button(modal_btns, text="Cancel", command=edit_modal.destroy, font=("Segoe UI", 9)).pack(
                side="right", padx=(6, 0)
            )
            save_edit_btn = tk.Button(
                modal_btns,
                text="Save Changes",
                command=_save_edit,
                font=("Segoe UI", 9, "bold"),
            )
            save_edit_btn.pack(side="right")
            title_entry.focus_set()

        def _handle_delete() -> None:
            sel = listbox.curselection()
            if not sel:
                messagebox.showinfo("Select Memory", "Select a memory entry to delete.", parent=win)
                return
            idx = int(sel[0])
            if idx < 0 or idx >= len(items_by_index):
                return
            target = items_by_index[idx]
            mem_id = int(target.get("id", 0))
            title = str(target.get("title", ""))

            confirm = messagebox.askyesno(
                "Confirm Delete",
                f"Delete memory #{mem_id} ('{title}') permanently from SQLite?",
                parent=win,
            )
            if not confirm:
                return

            delete_btn.config(state="disabled")

            def _worker() -> None:
                try:
                    removed = self.on_delete_memory(mem_id)  # type: ignore[misc]
                except Exception as exc:
                    err_msg = str(exc)
                    removed = False
                    self._ui_call(lambda: messagebox.showerror("Delete Error", err_msg, parent=win))

                def _after_delete() -> None:
                    if not win.winfo_exists():
                        return
                    delete_btn.config(state="normal")
                    if removed:
                        self.set_status(f"Deleted memory #{mem_id}: {title}")
                        _fetch_from_store()
                    else:
                        messagebox.showwarning("Not Deleted", f"Memory #{mem_id} could not be removed.", parent=win)

                self._ui_call(_after_delete)

            threading.Thread(target=_worker, daemon=True).start()

        bottom_row = tk.Frame(win)
        bottom_row.pack(fill="x", padx=14, pady=(0, 12))

        import_btn = tk.Button(
            bottom_row,
            text="Import JSON",
            command=_handle_import_json,
            font=("Segoe UI", 9),
        )
        import_btn.pack(side="left")

        export_btn = tk.Button(
            bottom_row,
            text="Export JSON",
            command=_handle_export_json,
            font=("Segoe UI", 9),
        )
        export_btn.pack(side="left", padx=(6, 0))

        tk.Button(bottom_row, text="Close", command=win.destroy, font=("Segoe UI", 9)).pack(side="right", padx=(6, 0))
        delete_btn = tk.Button(
            bottom_row,
            text="Delete Selected",
            command=_handle_delete,
            font=("Segoe UI", 9, "bold"),
        )
        delete_btn.pack(side="right", padx=(6, 0))
        edit_btn = tk.Button(
            bottom_row,
            text="Edit Selected",
            command=_handle_edit,
            font=("Segoe UI", 9, "bold"),
        )
        edit_btn.pack(side="right")

        _fetch_from_store()
        search_entry.focus_set()

    def _run_tk_loop(self) -> None:
        root = tk.Tk()
        root.title("ULTRON — Autonomous Engineering Mission Control")
        root.geometry("820x580")
        root.withdraw()
        self._root = root

        def _hud_send(text: str) -> None:
            if self.on_hud_message is not None:
                self.on_hud_message(text)

        self._hud = AssistantHUD(
            root,
            on_send=_hud_send,
            on_mic=self.on_listen_now,
            on_silence=self.on_silence_voice,
            on_briefing=self.on_briefing,
            on_toggle_sentinel=self.on_toggle_sentinel,
            on_toggle_mute_mic=self.on_toggle_mute_mic,
            on_toggle_live_voice=self._toggle_live_voice if self.on_toggle_live_voice is not None else None,
            on_emergency_stop=self.on_emergency_stop,
            get_telemetry=self.get_telemetry,
        )

        status_var = tk.StringVar(root, value="Ready — double-clap or click tray icon.")
        self._status_var = status_var
        tk.Label(root, textvariable=status_var, font=("Segoe UI", 9, "italic")).pack(
            anchor="w", padx=12, pady=(8, 0)
        )

        tk.Label(root, text="Project / Feature Request:", font=("Segoe UI", 10, "bold")).pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        req_entry = tk.Entry(root, font=("Segoe UI", 10))
        req_entry.pack(fill="x", padx=12)
        req_entry.insert(0, "Build a secure SaaS booking app with role-based access")
        self._req_entry = req_entry

        tk.Label(root, text="Reference Website / App URL (optional):", font=("Segoe UI", 10, "bold")).pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        url_entry = tk.Entry(root, font=("Segoe UI", 10))
        url_entry.pack(fill="x", padx=12)
        self._url_entry = url_entry

        output_box = scrolledtext.ScrolledText(root, wrap=tk.WORD, font=("Consolas", 9), height=19)
        output_box.pack(fill="both", expand=True, padx=12, pady=10)

        def _handle_run() -> None:
            request_text = req_entry.get().strip()
            target_url = url_entry.get().strip()
            if not request_text:
                return
            if self._mission_busy:
                self.set_status("A mission is already running; please wait for it to finish.")
                return
            self._mission_busy = True
            output_box.delete("1.0", tk.END)
            output_box.insert(
                tk.END,
                "Ultron agents running (Scout -> Architect -> Full-Stack -> Security -> Verify -> Delivery)...\n",
            )

            def _worker() -> None:
                try:
                    result = self.on_submit_mission(request_text, target_url)
                    formatted = (
                        "=== SCOUT BRIEF ===\n" + result.get("scout_brief", "") + "\n\n"
                        "=== ARCHITECTURE PLAN ===\n" + result.get("architecture_plan", "") + "\n\n"
                        "=== CODE BLUEPRINT ===\n" + result.get("code_blueprint", "") + "\n\n"
                        "=== SECURITY AUDIT ===\n" + result.get("security_audit", "") + "\n\n"
                        "=== TEST VERIFICATION ===\n" + result.get("test_summary", "") + "\n\n"
                        "=== CLIENT PACKAGE ===\n" + result.get("client_package", "")
                    )
                except Exception as exc:
                    formatted = f"Error running Ultron graph: {exc}"
                finally:
                    self._mission_busy = False
                self._ui_call(lambda: (output_box.delete("1.0", tk.END), output_box.insert(tk.END, formatted)))

            threading.Thread(target=_worker, daemon=True).start()

        def _handle_inspect_screen() -> None:
            if self.on_inspect_screen is None:
                return
            approved = messagebox.askyesno(
                "Share screen for analysis?",
                "ULTRON will capture the selected screen and send its pixels to an eligible free-tier cloud vision model. "
                "Visible personal information, messages or credentials may be included. Continue?",
                parent=root,
            )
            if not approved:
                self.set_status("Screen analysis cancelled; no screenshot was captured or sent.")
                return
            question = req_entry.get().strip() or "Inspect what is currently visible on my screen."
            output_box.delete("1.0", tk.END)
            output_box.insert(tk.END, "Capturing screen after your consent and checking free-only cloud vision...\n")

            def _worker() -> None:
                try:
                    analysis = self.on_inspect_screen(question, True)  # type: ignore[misc]
                except Exception as exc:
                    analysis = f"Screen inspection failed: {exc}"
                self._ui_call(lambda: (output_box.delete("1.0", tk.END), output_box.insert(tk.END, analysis)))

            threading.Thread(target=_worker, daemon=True).start()

        self._run_handler = _handle_run

        controls_row = tk.Frame(root)
        controls_row.pack(fill="x", padx=12, pady=(0, 10))

        tk.Label(
            controls_row,
            text="Risky actions require one-time approval",
            font=("Segoe UI", 9, "italic"),
        ).pack(side="left")

        tk.Button(
            controls_row,
            text="Open HUD",
            command=lambda: self._hud.show() if self._hud else None,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left", padx=(8, 0))

        tk.Button(
            controls_row,
            text="Remember Stack Preference",
            command=self._show_preference_modal,
            font=("Segoe UI", 9),
        ).pack(side="left", padx=(8, 0))

        if self.on_list_memories is not None and self.on_delete_memory is not None:
            tk.Button(
                controls_row,
                text="View Stored Memories",
                command=self._show_memories_modal,
                font=("Segoe UI", 9),
            ).pack(side="left", padx=(6, 0))

        if self.on_inspect_screen is not None:
            tk.Button(
                controls_row,
                text="Inspect Screen",
                command=_handle_inspect_screen,
                font=("Segoe UI", 9),
            ).pack(side="left", padx=(6, 0))

        if self.on_silence_voice is not None:
            tk.Button(
                controls_row,
                text="Silence Voice",
                command=self.on_silence_voice,
                font=("Segoe UI", 9),
            ).pack(side="left", padx=(6, 0))

        tk.Button(controls_row, text="Launch Ultron Pipeline", command=_handle_run, font=("Segoe UI", 10, "bold")).pack(
            side="right"
        )

        def _poll_queue() -> None:
            while not self._ui_queue.empty():
                kind, payload = self._ui_queue.get_nowait()
                if kind == "CALL":
                    try:
                        payload()
                    except tk.TclError:
                        pass  # target window was closed meanwhile
                    except Exception as exc:
                        print(f"[UltronUI] UI callback failed: {exc}")
                elif kind == "OPEN_HUD":
                    if self._hud is not None:
                        self._hud.show()
                elif kind == "HUD_MSG":
                    if self._hud is not None:
                        self._hud.add_message(payload[0], payload[1])
                elif kind == "HUD_APPROVAL":
                    if self._hud is not None:
                        self._hud.set_approval(payload or None)
                elif kind == "HUD_STATE":
                    if self._hud is not None:
                        self._hud.set_state(payload)
                elif kind == "HUD_SENTINEL":
                    if self._hud is not None:
                        self._hud.sync_sentinel(bool(payload))
                elif kind == "RUN_MISSION":
                    request_text, target_url = payload
                    if self._req_entry is not None and self._run_handler is not None:
                        self._open_prompt_window()
                        self._req_entry.delete(0, tk.END)
                        self._req_entry.insert(0, request_text)
                        if self._url_entry is not None:
                            self._url_entry.delete(0, tk.END)
                            self._url_entry.insert(0, target_url)
                        self._run_handler()
                elif kind == "OPEN_WINDOW":
                    self._open_prompt_window()
                elif kind == "OPEN_PREF_DIALOG":
                    self._show_preference_modal()
                elif kind == "OPEN_MEMORIES_DIALOG":
                    self._show_memories_modal()
                elif kind == "OPEN_PAIR_DIALOG":
                    self._show_pair_phone_modal()
                elif kind == "SET_REQUEST" and self._req_entry is not None:
                    self._open_prompt_window()
                    cleaned = payload.strip()
                    self._req_entry.delete(0, tk.END)
                    self._req_entry.insert(0, cleaned)
                elif kind == "STATUS" and self._status_var is not None:
                    self._status_var.set(payload)
                elif kind == "INFO":
                    self._open_prompt_window()
                    messagebox.showinfo("Ultron", payload, parent=root)
            root.after(100, _poll_queue)

        root.after(100, _poll_queue)
        root.protocol("WM_DELETE_WINDOW", root.withdraw)
        root.mainloop()

    def start(self, on_exit: Callable[[], None]) -> None:
        tk_thread = threading.Thread(target=self._run_tk_loop, name="ultron-tk-ui", daemon=True)
        tk_thread.start()

        menu = pystray.Menu(
            pystray.MenuItem("Open Assistant HUD", lambda icon, item: self.show_hud(), default=True),
            pystray.MenuItem("Open Mission Control", lambda icon, item: self._ui_queue.put(("OPEN_WINDOW", ""))),
            pystray.MenuItem("Pair Phone (Remote PWA)", lambda icon, item: self._ui_queue.put(("OPEN_PAIR_DIALOG", ""))),
            pystray.MenuItem("Disconnect All Phones", lambda icon, item: self._trigger_revoke_phones()),
            pystray.MenuItem(
                "Morning Briefing",
                lambda icon, item: self.on_briefing() if self.on_briefing else None,
            ),
            pystray.MenuItem("Remember Stack Preference", lambda icon, item: self.open_preference_dialog()),
            pystray.MenuItem("View Stored Memories", lambda icon, item: self.open_memories_dialog()),
            pystray.MenuItem("Sync Skills Now", lambda icon, item: self._trigger_sync_skills()),
            pystray.MenuItem("Open Latest Project Folder", lambda icon, item: self._trigger_open_latest_workspace()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Exit",
                lambda icon, item: (on_exit(), icon.stop()),
            ),
        )
        self._tray = pystray.Icon("Ultron", _create_ultron_icon(), "Ultron AI", menu)
        self._tray.run()
