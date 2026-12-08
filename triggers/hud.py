"""ULTRON Holographic Command Center HUD.

Must be created and driven on the Tk thread (``UltronDesktopUI`` forwards events through its UI queue).
States: ``idle`` | ``listening`` | ``thinking`` | ``planning`` | ``executing`` | ``speaking`` | ``warning`` | ``critical`` | ``alert``.
"""

from __future__ import annotations

import math
import tkinter as tk
from datetime import datetime
from typing import Any, Callable

# Holographic design tokens (electric cyan, ice blue, deep navy, teal, semantic accents)
BG = "#040914"
PANEL = "#0a1628"
PANEL_ALT = "#0f2038"
BORDER = "#124e78"
FG = "#e2e8f0"
MUTED = "#64748b"
CYAN = "#00f0ff"
ICE = "#7dd3fc"
TEAL = "#14b8a6"
VIOLET = "#a78bfa"
GREEN = "#22c55e"
AMBER = "#f59e0b"
RED = "#ef4444"

_STATE_COLORS = {
    "idle": CYAN,
    "listening": GREEN,
    "thinking": VIOLET,
    "planning": VIOLET,
    "executing": TEAL,
    "speaking": CYAN,
    "warning": AMBER,
    "critical": RED,
    "alert": RED,
}
_STATE_LABELS = {
    "idle": "STANDING BY",
    "listening": "LISTENING // AUDIO ACTIVE",
    "thinking": "THINKING // ANALYTICAL",
    "planning": "PLANNING // TASK GRAPH",
    "executing": "EXECUTING // ACTIVE",
    "speaking": "SPEAKING // VOICE OUT",
    "warning": "WARNING // ATTENTION",
    "critical": "CRITICAL // GUARDIAN ALERT",
    "alert": "ATTENTION",
}

_VIEWS = [
    ("home", "1. Command"),
    ("voice", "2. Voice"),
    ("agents", "3. Agents"),
    ("tasks", "4. Tasks"),
    ("memory", "5. Memory"),
    ("workspace", "6. Workspace"),
    ("vision", "7. Vision"),
    ("guardian", "8. Guardian"),
    ("diag", "9. Diagnostics"),
    ("settings", "10. Settings"),
]


def _blend(c1: str, c2: str, t: float) -> str:
    t = max(0.0, min(1.0, t))
    a = [int(c1[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{int(a[i] + (b[i] - a[i]) * t):02x}" for i in range(3))


class AssistantHUD:
    MAX_LINES = 600

    def __init__(
        self,
        root: tk.Tk,
        on_send: Callable[[str], None],
        on_mic: Callable[[], None] | None = None,
        on_silence: Callable[[], None] | None = None,
        on_briefing: Callable[[], None] | None = None,
        on_toggle_sentinel: Callable[[bool], None] | None = None,
        on_toggle_mute_mic: Callable[[bool], None] | None = None,
        on_toggle_live_voice: Callable[[], None] | None = None,
        on_emergency_stop: Callable[[], None] | None = None,
        get_telemetry: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        self._root = root
        self._on_send = on_send
        self._approval_action = ""
        self._on_mic = on_mic
        self._on_silence = on_silence
        self._on_briefing = on_briefing
        self._on_toggle_sentinel = on_toggle_sentinel
        self._on_toggle_mute_mic = on_toggle_mute_mic
        self._on_toggle_live_voice = on_toggle_live_voice
        self._on_emergency_stop = on_emergency_stop
        self._get_telemetry = get_telemetry

        self._state = "idle"
        self._phase = 0.0
        self._alert_until = 0.0
        self._pre_alert_state = "idle"
        self._active_view = "home"
        self._reduced_motion = tk.BooleanVar(root, value=False)
        self._panel_collapsed = False

        win = tk.Toplevel(root)
        win.title("ULTRON // HOLOGRAPHIC COMMAND CENTER")
        win.geometry("760x720")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", win.withdraw)
        win.withdraw()
        self._win = win

        # Top Guardian Core status bar
        top_bar = tk.Frame(win, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        top_bar.pack(fill="x", padx=10, pady=(8, 4))
        self._guardian_var = tk.StringVar(win, value="GUARDIAN: ACTIVE | MIC: READY | SENTINEL: ARMED")
        tk.Label(top_bar, textvariable=self._guardian_var, bg=PANEL, fg=ICE, font=("Consolas", 9, "bold")).pack(
            side="left", padx=10, pady=5
        )
        self._btn(top_bar, "Privacy Shutdown", self._privacy_shutdown, bg="#3b2608", fg="#fde68a").pack(
            side="right", padx=(4, 8), pady=3
        )
        self._btn(top_bar, "EMERGENCY STOP (Esc)", self._emergency_stop, bg="#450a0a", fg="#fecaca").pack(
            side="right", padx=4, pady=3
        )

        # Compact navigation rail
        nav = tk.Frame(win, bg=BG)
        nav.pack(fill="x", padx=10, pady=(2, 4))
        self._nav_buttons: dict[str, tk.Button] = {}
        for key, label in _VIEWS:
            b = self._btn(nav, label, lambda k=key: self.select_view(k), padx=6, pady=2)
            b.pack(side="left", padx=2)
            self._nav_buttons[key] = b

        # Holographic core canvas
        self._canvas = tk.Canvas(win, width=740, height=195, bg=BG, highlightthickness=1, highlightbackground=BORDER)
        self._canvas.pack(fill="x", padx=10)
        self._state_var = tk.StringVar(win, value=_STATE_LABELS["idle"])
        tk.Label(win, textvariable=self._state_var, bg=BG, fg=CYAN, font=("Consolas", 10, "bold")).pack(pady=(3, 0))

        # Collapsible telemetry / view detail strip
        self._telemetry_var = tk.StringVar(win, value="CPU: N/A | RAM: N/A | Tasks: 0 | Models: 0")
        self._detail_frame = tk.Frame(win, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        self._detail_frame.pack(fill="x", padx=10, pady=(4, 2))
        tk.Label(self._detail_frame, textvariable=self._telemetry_var, bg=PANEL, fg=ICE, font=("Consolas", 9), justify="left").pack(
            side="left", padx=10, pady=5
        )
        self._btn(self._detail_frame, "Toggle Panel", self._toggle_panel, padx=6, pady=2).pack(side="right", padx=6, pady=3)

        # Conversation / event log
        frame = tk.Frame(win, bg=BG)
        frame.pack(fill="both", expand=True, padx=10, pady=(4, 4))
        self._log = tk.Text(
            frame, wrap="word", bg=PANEL, fg=FG, insertbackground=CYAN, relief="flat",
            highlightbackground=BORDER, highlightthickness=1,
            font=("Segoe UI", 10), padx=10, pady=8, state="disabled",
        )
        scroll = tk.Scrollbar(frame, command=self._log.yview)
        self._log.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self._log.pack(side="left", fill="both", expand=True)
        self._log.tag_configure("ts", foreground=MUTED, font=("Consolas", 8))
        self._log.tag_configure("user", foreground=ICE)
        self._log.tag_configure("ultron", foreground=FG)
        self._log.tag_configure("system", foreground=TEAL, font=("Segoe UI", 9, "italic"))
        self._log.tag_configure("alert", foreground=RED, font=("Segoe UI", 10, "bold"))

        entry_row = tk.Frame(win, bg=BG)
        entry_row.pack(fill="x", padx=10, pady=(4, 4))
        self._entry = tk.Entry(
            entry_row, bg=PANEL_ALT, fg=FG, insertbackground=CYAN, relief="flat",
            highlightbackground=BORDER, highlightthickness=1, font=("Segoe UI", 11)
        )
        self._entry.pack(side="left", fill="x", expand=True, ipady=6)
        self._entry.bind("<Return>", lambda _e: self._send())
        self._btn(entry_row, "Transmit", self._send, bg="#0c4a6e", fg=CYAN).pack(side="left", padx=(6, 0))

        # One-shot approval controls are shown only for a specific pending risky action.
        self._approval_frame = tk.Frame(win, bg="#241b08", highlightbackground=AMBER, highlightthickness=1)
        self._approval_var = tk.StringVar(win, value="")
        self._approval_label = tk.Label(
            self._approval_frame, textvariable=self._approval_var, bg="#241b08", fg="#fde68a",
            font=("Consolas", 9, "bold"), justify="left", wraplength=520,
        )
        self._approval_label.pack(side="left", fill="x", expand=True, padx=10, pady=7)
        self._approve_button = self._btn(self._approval_frame, "Allow Once", self._approve_action, bg="#14532d", fg="#bbf7d0")
        self._approve_button.pack(side="right", padx=5, pady=4)
        self._deny_button = self._btn(self._approval_frame, "Deny", self._deny_action, bg="#450a0a", fg="#fecaca")
        self._deny_button.pack(side="right", padx=5, pady=4)

        row = tk.Frame(win, bg=BG)
        row.pack(fill="x", padx=10, pady=(2, 10))
        if on_mic is not None:
            self._btn(row, "Listen", on_mic).pack(side="left")
        if on_silence is not None:
            self._btn(row, "Silence", on_silence).pack(side="left", padx=(6, 0))
        if on_briefing is not None:
            self._btn(row, "Briefing", on_briefing).pack(side="left", padx=(6, 0))
        if on_toggle_live_voice is not None:
            self._btn(row, "Gemini Live (mic → Google)", on_toggle_live_voice, bg="#123047", fg=CYAN).pack(
                side="left", padx=(6, 0)
            )

        self._sentinel_var = tk.BooleanVar(win, value=True)
        if on_toggle_sentinel is not None:
            tk.Checkbutton(
                row, text="Sentinel", variable=self._sentinel_var, bg=BG, fg=FG, selectcolor=PANEL,
                activebackground=BG, activeforeground=FG,
                command=lambda: self._update_sentinel(bool(self._sentinel_var.get())),
            ).pack(side="left", padx=(10, 0))

        self._mute_var = tk.BooleanVar(win, value=False)
        if on_toggle_mute_mic is not None:
            tk.Checkbutton(
                row, text="Mute mic", variable=self._mute_var, bg=BG, fg=FG, selectcolor=PANEL,
                activebackground=BG, activeforeground=FG,
                command=lambda: self._update_mute(bool(self._mute_var.get())),
            ).pack(side="left", padx=(6, 0))

        tk.Checkbutton(
            row, text="Reduced Motion", variable=self._reduced_motion, bg=BG, fg=MUTED, selectcolor=PANEL,
            activebackground=BG, activeforeground=FG,
        ).pack(side="left", padx=(6, 0))

        self._top_var = tk.BooleanVar(win, value=True)
        tk.Checkbutton(
            row, text="On top", variable=self._top_var, bg=BG, fg=FG, selectcolor=PANEL,
            activebackground=BG, activeforeground=FG,
            command=lambda: win.attributes("-topmost", bool(self._top_var.get())),
        ).pack(side="right")

        win.bind("<Escape>", lambda _e: self._emergency_stop())
        self.select_view("home")
        self._animate()

    # ----------------------------------------------------------------- UI --
    @staticmethod
    def _btn(
        parent: tk.Misc,
        text: str,
        command: Callable[[], None],
        bg: str = PANEL_ALT,
        fg: str = ICE,
        padx: int = 10,
        pady: int = 3,
    ) -> tk.Button:
        return tk.Button(
            parent, text=text, command=command, bg=bg, fg=fg, activebackground=BORDER,
            activeforeground=CYAN, relief="flat", padx=padx, pady=pady, font=("Segoe UI", 9),
        )

    def select_view(self, view_key: str) -> None:
        self._active_view = view_key
        for k, btn in self._nav_buttons.items():
            btn.configure(bg="#0c4a6e" if k == view_key else PANEL_ALT, fg=CYAN if k == view_key else ICE)
        self._refresh_telemetry()

    def _toggle_panel(self) -> None:
        self._panel_collapsed = not self._panel_collapsed
        if self._panel_collapsed:
            self._telemetry_var.set("Panel collapsed — click Toggle Panel to expand")
        else:
            self._refresh_telemetry()

    def _update_sentinel(self, enabled: bool) -> None:
        if self._on_toggle_sentinel is not None:
            self._on_toggle_sentinel(enabled)
        self._refresh_guardian_bar()

    def _update_mute(self, muted: bool) -> None:
        if self._on_toggle_mute_mic is not None:
            self._on_toggle_mute_mic(muted)
        if muted and self._state == "listening":
            self.set_state("idle")
        self._refresh_guardian_bar()

    def _emergency_stop(self) -> None:
        if self._on_silence is not None:
            self._on_silence()
        if self._on_emergency_stop is not None:
            self._on_emergency_stop()
        self.set_state("critical")
        self.add_message("alert", "EMERGENCY STOP engaged: voice/active operations halted.")

    def _privacy_shutdown(self) -> None:
        self._mute_var.set(True)
        self._sentinel_var.set(False)
        self._update_mute(True)
        self._update_sentinel(False)
        self.add_message("system", "Privacy Shutdown: microphone muted and Sentinel paused.")

    def _refresh_guardian_bar(self) -> None:
        mic = "MUTED" if self._mute_var.get() else "READY"
        sent = "ARMED" if self._sentinel_var.get() else "PAUSED"
        self._guardian_var.set(f"GUARDIAN: ACTIVE | MIC: {mic} | SENTINEL: {sent} | VIEW: {self._active_view.upper()}")

    def _refresh_telemetry(self) -> None:
        if self._panel_collapsed:
            return
        data = self._get_telemetry() if self._get_telemetry else {}
        cpu = f"{data['cpu_percent']:.0f}%" if isinstance(data.get("cpu_percent"), (int, float)) else "N/A"
        ram = f"{data['ram_percent']:.0f}%" if isinstance(data.get("ram_percent"), (int, float)) else "N/A"
        disk = f"{data['disk_free_gb']} GB" if data.get("disk_free_gb") is not None else "N/A"
        tasks = data.get("active_tasks", 0)
        models = data.get("loaded_models", 0)
        self._telemetry_var.set(
            f"[{self._active_view.upper()}] CPU: {cpu} | RAM: {ram} | Disk Free: {disk} | Tasks: {tasks} | Models: {models}"
        )
        self._refresh_guardian_bar()

    def _send(self) -> None:
        text = self._entry.get().strip()
        if not text:
            return
        self._entry.delete(0, tk.END)
        self.add_message("user", text)
        self._on_send(text)

    def show(self) -> None:
        self._win.deiconify()
        self._win.lift()
        self._entry.focus_set()

    def hide(self) -> None:
        self._win.withdraw()

    def is_visible(self) -> bool:
        return bool(self._win.winfo_exists()) and self._win.state() != "withdrawn"

    def add_message(self, role: str, text: str) -> None:
        if not text or not self._win.winfo_exists():
            return
        tag = role if role in ("user", "ultron", "system", "alert") else "ultron"
        speaker = {"user": "YOU", "ultron": "ULTRON", "system": "SYS", "alert": "ALERT"}[tag]
        self._log.configure(state="normal")
        self._log.insert(tk.END, f"{datetime.now():%H:%M} ", "ts")
        self._log.insert(tk.END, f"{speaker}  ", tag)
        self._log.insert(tk.END, text.strip() + "\n\n", tag)
        lines = int(self._log.index("end-1c").split(".")[0])
        if lines > self.MAX_LINES:
            self._log.delete("1.0", f"{lines - self.MAX_LINES}.0")
        self._log.configure(state="disabled")
        self._log.see(tk.END)

    def set_approval(self, action: str | None) -> None:
        """Show or clear the one-shot permission card for a pending action."""
        self._approval_action = (action or "").strip()
        if not self._approval_action:
            self._approval_frame.pack_forget()
            return
        self._approval_var.set(f"PERMISSION REQUIRED — {self._approval_action[:320]}")
        self._approve_button.configure(state="normal", text="Allow Once")
        self._deny_button.configure(state="normal")
        self._approval_frame.pack(fill="x", padx=10, pady=(0, 4))

    def _submit_approval(self, response: str) -> None:
        if not self._approval_action:
            return
        self._approve_button.configure(state="disabled", text="Waiting…")
        self._deny_button.configure(state="disabled")
        self._on_send(response)

    def _approve_action(self) -> None:
        self._submit_approval("yes")

    def _deny_action(self) -> None:
        self._submit_approval("no")

    def set_state(self, state: str) -> None:
        if state not in _STATE_COLORS:
            return
        # Never display listening state when microphone is muted
        if state == "listening" and self._mute_var.get():
            state = "idle"
        if state in ("alert", "critical"):
            self._pre_alert_state = self._state if self._state not in ("alert", "critical") else self._pre_alert_state
            self._alert_until = self._phase + 4.0
        self._state = state
        self._state_var.set(_STATE_LABELS[state])

    def sync_sentinel(self, enabled: bool) -> None:
        self._sentinel_var.set(enabled)
        self._refresh_guardian_bar()

    # ---------------------------------------------------------- animation --
    def _animate(self) -> None:
        if not self._win.winfo_exists():
            return
        if not self._reduced_motion.get():
            self._phase += 0.04
        if self._state in ("alert", "critical") and self._phase >= self._alert_until:
            self.set_state(self._pre_alert_state if self._pre_alert_state not in ("alert", "critical") else "idle")

        if int(self._phase * 25) % 50 == 0:
            self._refresh_telemetry()

        if self._win.state() != "withdrawn":
            self._draw()
        self._root.after(40, self._animate)

    def _draw(self) -> None:
        c = self._canvas
        c.delete("all")
        w = max(460, int(c.winfo_width() or 740))
        cx, cy, base = w // 2, 95, 34
        color = _STATE_COLORS[self._state]
        p = 0.0 if self._reduced_motion.get() else self._phase

        # Subtle holographic technical grid & crosshairs
        for gx in range(0, w, 40):
            c.create_line(gx, 0, gx, 195, fill="#081629")
        for gy in range(0, 195, 32):
            c.create_line(0, gy, w, gy, fill="#081629")
        c.create_line(cx - 150, cy, cx - 75, cy, fill=_blend(color, BG, 0.7))
        c.create_line(cx + 75, cy, cx + 150, cy, fill=_blend(color, BG, 0.7))

        if self._state == "idle":
            pulse = 1.0 + 0.04 * math.sin(p * 1.5)
            rings = [(base + 14, 0.7), (base + 28, 0.85), (base + 42, 0.9)]
        elif self._state == "speaking":
            pulse = 1.0 + 0.16 * abs(math.sin(p * 5.5))
            rings = [(base + 12 + 8 * math.sin(p * 4), 0.5), (base + 26 + 10 * math.sin(p * 4 + 1), 0.75)]
        elif self._state == "listening":
            pulse = 1.0 + 0.07 * math.sin(p * 3)
            rings = [(base + ((p * 28 + k * 18) % 54), 0.25 + 0.6 * (((p * 28 + k * 18) % 54) / 54)) for k in range(3)]
        elif self._state in ("thinking", "planning", "executing"):
            pulse = 1.0 + 0.03 * math.sin(p * 3)
            rings = [(base + 16, 0.72), (base + 34, 0.85)]
        else:  # warning / critical / alert
            blink = 0.5 + 0.5 * math.sin(p * 9)
            pulse = 1.0 + 0.1 * blink
            rings = [(base + 16, 0.35 + 0.4 * blink), (base + 32, 0.65)]

        for radius, fade in rings:
            c.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, outline=_blend(color, BG, fade), width=2)

        # Orbital analytical arcs
        start = (p * 180) % 360
        r_arc = base + 22
        c.create_arc(cx - r_arc, cy - r_arc, cx + r_arc, cy + r_arc, start=start, extent=95, style="arc", outline=color, width=3)
        c.create_arc(cx - r_arc, cy - r_arc, cx + r_arc, cy + r_arc, start=start + 180, extent=75, style="arc", outline=_blend(color, BG, 0.45), width=2)

        # Audio waveform bars for listening / speaking
        if self._state in ("listening", "speaking"):
            for i in range(-6, 7):
                if abs(i) <= 2:
                    continue
                bx = cx + i * 18
                amp = 8 + 18 * abs(math.sin(p * 6 + i * 0.7))
                c.create_line(bx, cy - amp, bx, cy + amp, fill=color, width=3)

        r = base * pulse
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=_blend(color, BG, 0.55), outline=color, width=3)
        r2 = r * 0.48
        c.create_oval(cx - r2, cy - r2, cx + r2, cy + r2, fill=_blend(color, "#ffffff", 0.35), outline="")
        c.create_text(cx, 182, text="U L T R O N // H O L O - C O R E", fill=ICE, font=("Consolas", 8))
