"""Always-on-top live companion HUD for Rooki screen vision and streaming.

Tk owns its own UI thread. The vision loop polls a thread-safe command queue,
so OpenCV and capture state are only changed by the vision thread.
"""
from __future__ import annotations

from queue import Empty, Queue
import random
import threading
import time

from .avatar_assets import load_avatar_sprites, sprite_key_for_emotion
from .theme import (
    AnimatedAvatarCanvas,
    RookiPalette,
    apply_rooki_window_icon,
    bind_button_hover,
    make_checkered_bar,
)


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
            "lip_rms": "0",
            "profile": "normal",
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
        p = RookiPalette
        root = tk.Tk()
        root.title("Rooki.exe — Live HUD")
        root.geometry("436x706+20+40")
        root.resizable(False, True)
        root.attributes("-topmost", True)
        root.configure(bg=p.BG_DARK)
        root.protocol("WM_DELETE_WINDOW", lambda: self._commands.put("stop"))
        apply_rooki_window_icon(root, tk)

        # Load smoothly anti-aliased 16-sprite 2D Anime Rook VTuber pack
        avatar_sprites = load_avatar_sprites(tk, size=112)

        hero = tk.Frame(root, bg=p.BG_HEADER, highlightbackground=p.VIOLET, highlightthickness=1)
        hero.pack(fill="x", padx=10, pady=(10, 0))

        headpat_state = {"until": 0.0}

        def _on_hud_headpat() -> None:
            headpat_state["until"] = time.monotonic() + 2.2
            with self._status_lock:
                self._live["commentary"] = "H-hey! Don't pat me mid-game, chat is watching!"

        avatar_canvas: AnimatedAvatarCanvas | None = None
        if avatar_sprites:
            avatar_canvas = AnimatedAvatarCanvas(
                hero, tk, avatar_sprites, size=104, bg=p.BG_STAGE, on_headpat=_on_hud_headpat,
            )
            avatar_canvas.canvas.pack(side="left", padx=(6, 8), pady=5)

        hero_right = tk.Frame(hero, bg=p.BG_HEADER)
        hero_right.pack(side="left", fill="both", expand=True, padx=(0, 8), pady=6)

        top = tk.Frame(hero_right, bg=p.BG_HEADER)
        top.pack(fill="x")
        tk.Label(
            top, text="♟  ROOKI.exe", bg=p.BG_HEADER, fg=p.TEXT,
            font=("Segoe UI", 12, "bold"), anchor="w",
        ).pack(side="left")
        mode_badge = tk.Label(
            top, text="OBSERVE", bg=p.VIOLET, fg="#ffffff",
            font=("Segoe UI", 8, "bold"), padx=8, pady=2,
        )
        mode_badge.pack(side="right")

        status = tk.Label(
            hero_right, text="Starting capture…", bg=p.BG_HEADER, fg=p.TEXT_MUTED,
            font=("Segoe UI", 9), anchor="w", justify="left", wraplength=248,
        )
        status.pack(fill="x", pady=(6, 0))

        make_checkered_bar(root, tk, height=4).pack(fill="x", padx=10, pady=(0, 6))

        details = tk.Frame(
            root, bg=p.BG_CARD, padx=10, pady=8,
            highlightthickness=1, highlightbackground=p.BORDER,
        )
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
            row = tk.Frame(details, bg=p.BG_CARD)
            row.pack(fill="x", pady=(0, 3))
            head_color = p.GOLD if key in {"eval", "rooki"} else (p.LAVENDER if key in {"emotion", "commentary"} else p.EMERALD_TEXT)
            tk.Label(
                row, text=heading, bg=p.BG_CARD, fg=head_color,
                font=("Segoe UI", 7, "bold"), anchor="w",
            ).pack(fill="x")
            value = tk.Label(
                row, text=self._live[key], bg=p.BG_CARD, fg=p.TEXT,
                font=("Segoe UI", 9), anchor="w", justify="left", wraplength=375,
            )
            value.pack(fill="x")
            fields[key] = value

        # Primary action buttons
        primary = tk.Frame(root, bg=p.BG_DARK)
        primary.pack(fill="x", padx=10, pady=(0, 2))
        start_button = tk.Button(
            primary, text="▶ Start Game", command=lambda: self._commands.put("start"),
            bg=p.EMERALD, fg="#ffffff", activebackground=p.EMERALD_HOVER,
            activeforeground="#ffffff", relief="flat", bd=0,
            font=("Segoe UI", 9, "bold"), padx=8, pady=7, state="disabled",
        )
        start_button.pack(side="left", expand=True, fill="x", padx=(0, 3))
        bind_button_hover(start_button, p.EMERALD, p.EMERALD_HOVER)

        approve_button = tk.Button(
            primary, text="Approve Move", command=lambda: self._commands.put("approve"),
            bg=p.VIOLET, fg="#ffffff", activebackground=p.VIOLET_HOVER,
            activeforeground="#ffffff", relief="flat", bd=0,
            font=("Segoe UI", 9, "bold"), padx=8, pady=7, state="disabled",
        )
        approve_button.pack(side="left", expand=True, fill="x", padx=(3, 0))
        bind_button_hover(approve_button, p.VIOLET, p.VIOLET_HOVER)

        ready_hint = tk.Label(
            root, text="", bg=p.BG_DARK, fg=p.TEXT_SUBTLE,
            font=("Segoe UI", 8), anchor="w", justify="left", wraplength=390,
        )
        ready_hint.pack(fill="x", padx=12, pady=(1, 4))

        row1 = tk.Frame(root, bg=p.BG_DARK)
        row1.pack(fill="x", padx=8, pady=2)
        row2 = tk.Frame(root, bg=p.BG_DARK)
        row2.pack(fill="x", padx=8, pady=(2, 8))

        def add_button(parent, label: str, command: str, bg: str = p.SEC_BTN, hover: str = p.SEC_HOVER) -> None:
            btn = tk.Button(
                parent, text=label, command=lambda: self._commands.put(command),
                bg=bg, fg="#ffffff", activebackground=hover,
                activeforeground="#ffffff", relief="flat", bd=0,
                font=("Segoe UI", 8, "bold"), padx=6, pady=6,
            )
            btn.pack(side="left", expand=True, fill="x", padx=2)
            bind_button_hover(btn, bg, hover)

        add_button(row1, "Pause", "pause")
        add_button(row1, "Resume", "resume")
        add_button(row1, "Rescan", "rescan")
        add_button(row1, "Flip", "flip")

        add_button(row2, "Preview", "toggle_preview")
        add_button(row2, "Mute", "mute")
        add_button(row2, "Diag", "export_diag")
        add_button(row2, "E-STOP", "emergency_stop", bg=p.DANGER, hover=p.DANGER_HOVER)
        add_button(row2, "Quit", "stop", bg=p.GHOST_BTN, hover=p.GHOST_HOVER)

        self._ready.set()
        now_t = time.monotonic()
        anim_state = {
            "next_blink": now_t + random.uniform(2.6, 4.8),
            "blink_until": 0.0,
            "winking": False,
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
            is_evil = live.get("profile", "normal").strip().casefold() == "evil"
            mode_badge.configure(
                text=("EVIL • " if is_evil else "") + live.get("mode", "Observe").upper(),
                bg=(p.EVIL if is_evil else p.VIOLET),
            )
            hero.configure(highlightbackground=(p.EVIL_GLOW if is_evil else p.VIOLET))
            for key, widget in fields.items():
                widget.configure(text=live.get(key, ""))
            speaking = live.get("avatar_state", "idle") == "speaking"
            if avatar_canvas is not None and avatar_sprites:
                now = time.monotonic()
                if now >= anim_state["next_blink"]:
                    anim_state["blink_until"] = now + 0.14
                    anim_state["winking"] = (not is_evil) and (random.random() < 0.10)
                    anim_state["next_blink"] = now + random.uniform(2.8, 5.4)
                blinking = (now < anim_state["blink_until"]) and not anim_state["winking"]
                winking = (now < anim_state["blink_until"]) and anim_state["winking"]
                patting = now < headpat_state["until"]
                lip_mouth = live.get("lip_mouth", "closed") if speaking else "closed"
                try:
                    rms = float(live.get("lip_rms", "0") or 0.0)
                except ValueError:
                    rms = 0.0
                emo = "blush" if patting else live.get("emotion", "Amused")
                sp_key = sprite_key_for_emotion(
                    emo,
                    speaking=speaking,
                    mouth=lip_mouth,
                    blinking=blinking,
                    winking=winking,
                    profile=("evil" if is_evil else "normal"),
                )
                avatar_canvas.update_frame(
                    sp_key,
                    speaking=speaking,
                    rms=rms,
                    mood=("blush" if patting else emo.strip().casefold()),
                    evil=is_evil,
                    now=now,
                )
            start_button.configure(state=("normal" if ready else "disabled"))
            pending = live.get("pending_move", "")
            approve_button.configure(
                state=("normal" if approve else "disabled"),
                text=(f"Approve {pending}" if approve and pending else "Approve Move"),
            )
            ready_hint.configure(text=live.get("ready_reason", ""))
            root.after(45 if speaking else 95, refresh)

        root.after(95, refresh)
        try:
            root.mainloop()
        finally:
            avatar_sprites.clear()
