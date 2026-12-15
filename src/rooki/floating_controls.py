"""Always-on-top live companion HUD for Rooki screen vision and streaming.

Tk owns its own UI thread. The vision loop polls a thread-safe command queue,
so OpenCV and capture state are only changed by the vision thread.
"""
from __future__ import annotations

from queue import Empty, Queue
import random
import threading
import time

from .avatar_assets import AVATAR_ASSETS_DIR, load_avatar_sprites, sprite_key_for_emotion


class FloatingControls:
    """Compact Windows-friendly live HUD matching the Rooki Control Center blueprint."""

    VALID_COMMANDS = frozenset({
        "start",
        "approve",
        "pause",
        "resume",
        "rescan",
        "toggle_preview",
        "flip",
        "mute",
        "export_diag",
        "emergency_stop",
        "stop",
        "close",
    })

    def __init__(self) -> None:
        self._commands: Queue[str] = Queue()
        self._status_lock = threading.Lock()
        self._status = "Starting capture…"
        self._ready_to_start = False
        self._approve_ready = False
        self._live = {
            "mode": "Observe",
            "window": "—",
            "board": "Waiting for board recognition",
            "orientation": "White bottom",
            "detected": "—",
            "rooki": "—",
            "eval": "—",
            "opening": "—",
            "emotion": "Amused",
            "avatar_state": "idle",
            "lip_mouth": "closed",
            "commentary": "Rooki is watching the board.",
            "voice": "Voice: disabled",
            "history": "No moves yet",
            "ready_reason": "Waiting for a verified 64/64 board",
            "pending_move": "",
        }
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._closed = threading.Event()
        self._shutdown = threading.Event()
        self.error: BaseException | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, name="rooki-floating-controls", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(timeout=15):
            raise RuntimeError("Rooki floating controls did not initialize in time.")
        if self.error is not None:
            raise RuntimeError(f"Could not start Rooki floating controls: {self.error}") from self.error

    def set_status(self, status: str) -> None:
        with self._status_lock:
            self._status = str(status)[:120]

    def set_ready(self, ready: bool, *, reason: str | None = None) -> None:
        with self._status_lock:
            self._ready_to_start = bool(ready)
            if reason is not None:
                self._live["ready_reason"] = str(reason)[:160]

    def set_approve_ready(self, ready: bool, *, move_label: str = "") -> None:
        with self._status_lock:
            self._approve_ready = bool(ready)
            self._live["pending_move"] = str(move_label)[:60]

    def set_live_data(self, **values: str) -> None:
        """Publish live game/voice information from the vision thread."""
        allowed = set(self._live)
        with self._status_lock:
            for key, value in values.items():
                if key in allowed:
                    self._live[key] = str(value)[:240]

    def drain_commands(self) -> list[str]:
        commands: list[str] = []
        while True:
            try:
                commands.append(self._commands.get_nowait())
            except Empty:
                return commands

    def stop(self) -> None:
        if self._thread is None or self._closed.is_set():
            return
        self._shutdown.set()
        self._thread.join()

    def _run(self) -> None:
        import gc

        tk_mod = None
        try:
            import tkinter as tk

            tk_mod = tk
            self._run_tk_loop(tk)
        except BaseException as exc:
            self.error = exc
            self._ready.set()
        finally:
            if tk_mod is not None:
                try:
                    tk_mod._default_root = None
                except Exception:
                    pass
            gc.collect()
            self._closed.set()

    def _run_tk_loop(self, tk) -> None:
        root = tk.Tk()
        root.title("Rooki.exe — Live HUD")
        root.geometry("430x690+20+40")
        root.resizable(False, True)
        root.attributes("-topmost", True)
        root.configure(bg="#141820")
        root.protocol("WM_DELETE_WINDOW", lambda: self._commands.put("stop"))

        # Load smoothly anti-aliased 2D Anime Rook VTuber sprites inside the Tk thread
        avatar_sprites = load_avatar_sprites(tk, size=128)

        hero = tk.Frame(root, bg="#19132b", highlightbackground="#6d28d9", highlightthickness=1)
        hero.pack(fill="x", padx=10, pady=(10, 6))

        avatar_label = None
        if "idle" in avatar_sprites:
            avatar_label = tk.Label(
                hero, image=avatar_sprites["idle"], bg="#19132b", bd=0,
            )
            avatar_label.pack(side="left", padx=(6, 8), pady=4)

        hero_right = tk.Frame(hero, bg="#19132b")
        hero_right.pack(side="left", fill="both", expand=True, padx=(0, 8), pady=6)

        top = tk.Frame(hero_right, bg="#19132b")
        top.pack(fill="x")
        tk.Label(
            top, text="♟  ROOKI.exe", bg="#19132b", fg="#f3f5f7",
            font=("Segoe UI", 12, "bold"), anchor="w",
        ).pack(side="left")
        mode_badge = tk.Label(
            top, text="OBSERVE", bg="#3b1d6a", fg="#e9d5ff",
            font=("Segoe UI", 8, "bold"), padx=8, pady=2,
        )
        mode_badge.pack(side="right")

        status = tk.Label(
            hero_right, text="Starting capture…", bg="#19132b", fg="#cbd5e1",
            font=("Segoe UI", 9), anchor="w", justify="left", wraplength=250,
        )
        status.pack(fill="x", pady=(6, 0))

        details = tk.Frame(root, bg="#1e2430", padx=10, pady=8)
        details.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        fields: dict[str, object] = {}
        for key, heading in (
            ("window", "EYES • WINDOW"),
            ("board", "BOARD STATUS"),
            ("orientation", "ORIENTATION"),
            ("detected", "OPPONENT'S LAST MOVE"),
            ("rooki", "ROOKI'S MOVE"),
            ("eval", "VERIFIED EVAL / ENGINE"),
            ("opening", "OPENING"),
            ("voice", "VOICE / MICROPHONE"),
            ("emotion", "PERSONALITY STATE"),
            ("commentary", "ROOKI SAYS"),
            ("history", "RECENT MOVES"),
        ):
            row = tk.Frame(details, bg="#1e2430")
            row.pack(fill="x", pady=(0, 3))
            tk.Label(
                row, text=heading, bg="#1e2430", fg="#7fd7ad",
                font=("Segoe UI", 7, "bold"), anchor="w",
            ).pack(fill="x")
            value = tk.Label(
                row, text=self._live[key], bg="#1e2430", fg="#f3f5f7",
                font=("Segoe UI", 9), anchor="w", justify="left", wraplength=355,
            )
            value.pack(fill="x")
            fields[key] = value

        # Primary action buttons
        primary = tk.Frame(root, bg="#141820")
        primary.pack(fill="x", padx=10, pady=(0, 2))
        start_button = tk.Button(
            primary, text="Start Game", command=lambda: self._commands.put("start"),
            bg="#176b45", fg="#ffffff", activebackground="#21865a",
            activeforeground="#ffffff", relief="flat", bd=0,
            font=("Segoe UI", 9, "bold"), padx=8, pady=6, state="disabled",
        )
        start_button.pack(side="left", expand=True, fill="x", padx=(0, 3))

        approve_button = tk.Button(
            primary, text="Approve Move", command=lambda: self._commands.put("approve"),
            bg="#285999", fg="#ffffff", activebackground="#3773c2",
            activeforeground="#ffffff", relief="flat", bd=0,
            font=("Segoe UI", 9, "bold"), padx=8, pady=6, state="disabled",
        )
        approve_button.pack(side="left", expand=True, fill="x", padx=(3, 0))

        ready_hint = tk.Label(
            root, text="", bg="#141820", fg="#8d99aa",
            font=("Segoe UI", 8), anchor="w", justify="left", wraplength=375,
        )
        ready_hint.pack(fill="x", padx=12, pady=(1, 4))

        row1 = tk.Frame(root, bg="#141820")
        row1.pack(fill="x", padx=8, pady=2)
        row2 = tk.Frame(root, bg="#141820")
        row2.pack(fill="x", padx=8, pady=(2, 8))

        def add_button(parent, label: str, command: str, bg: str = "#2d3646") -> None:
            tk.Button(
                parent, text=label, command=lambda: self._commands.put(command),
                bg=bg, fg="#ffffff", activebackground="#46566b",
                activeforeground="#ffffff", relief="flat", bd=0,
                font=("Segoe UI", 8, "bold"), padx=6, pady=6,
            ).pack(side="left", expand=True, fill="x", padx=2)

        add_button(row1, "Pause", "pause")
        add_button(row1, "Resume", "resume")
        add_button(row1, "Rescan", "rescan")
        add_button(row1, "Flip", "flip")

        add_button(row2, "Preview", "toggle_preview")
        add_button(row2, "Mute", "mute")
        add_button(row2, "Diag", "export_diag")
        add_button(row2, "E-STOP", "emergency_stop", bg="#a61e2a")
        add_button(row2, "Quit", "stop", bg="#422a34")

        self._ready.set()
        now_t = time.monotonic()
        mouth_state = {
            "open": False,
            "last_key": "idle",
            "next_blink": now_t + random.uniform(2.6, 4.8),
            "blink_until": 0.0,
        }

        def refresh() -> None:
            if self._shutdown.is_set():
                root.destroy()
                return
            if self._closed.is_set():
                return
            with self._status_lock:
                current = self._status
                ready = self._ready_to_start
                approve = self._approve_ready
                live = dict(self._live)
            status.configure(text=current)
            mode_badge.configure(text=live.get("mode", "Observe").upper())
            for key, widget in fields.items():
                widget.configure(text=live.get(key, ""))
            if avatar_label is not None and avatar_sprites:
                now = time.monotonic()
                if now >= mouth_state["next_blink"]:
                    mouth_state["blink_until"] = now + 0.14
                    mouth_state["next_blink"] = now + random.uniform(2.8, 5.4)
                blinking = now < mouth_state["blink_until"]
                speaking = live.get("avatar_state", "idle") == "speaking"
                lip_mouth = live.get("lip_mouth", "closed") if speaking else "closed"
                sp_key = sprite_key_for_emotion(
                    live.get("emotion", "Amused"),
                    speaking=speaking,
                    mouth=lip_mouth,
                    blinking=blinking,
                )
                if sp_key != mouth_state["last_key"] and sp_key in avatar_sprites:
                    avatar_label.configure(image=avatar_sprites[sp_key])
                    mouth_state["last_key"] = sp_key
            start_button.configure(state=("normal" if ready else "disabled"))
            pending = live.get("pending_move", "")
            approve_button.configure(
                state=("normal" if approve else "disabled"),
                text=(f"Approve {pending}" if approve and pending else "Approve Move"),
            )
            ready_hint.configure(text=live.get("ready_reason", ""))
            root.after(50 if live.get("avatar_state") == "speaking" else 140, refresh)

        root.after(100, refresh)
        try:
            root.mainloop()
        finally:
            avatar_sprites.clear()
