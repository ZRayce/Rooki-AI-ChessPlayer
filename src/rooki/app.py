"""Unified Desktop Control Center for Rooki.exe.

Provides a zero-CLI, easy-to-use Windows desktop launcher for:
- Instant play on the built-in interactive Practice Chessboard vs Rooki
- Launching the permitted Local Vision Target board for safe calibration/testing
- Launching Screen Vision Companion with live window picker, mode/style/voice/OBS/chat toggles
- Easy multi-platform Stream Chat setup (Twitch zero-token/EventSub, YouTube Live, Kick)
  with live comment feed, AI smart responder, and built-in offline Chat Simulator
- One-click Settings, Stockfish/Vosk auto-discovery & live tests, Memory & Privacy controls
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import threading
import webbrowser

from .avatar_assets import AVATAR_ASSETS_DIR, load_avatar_sprites, load_smooth_tk_image
from .chat_responder import LiveGameContext, OptionalLLMClient, StreamChatResponder
from .diagnostics import run_checks
from .highlights import HighlightLogger
from .memory import RookiMemory
from .move_selector import DifficultyLevel, PlayingStyle
from .performance import (
    PERFORMANCE_PRESETS,
    apply_performance_preset,
    detect_hardware,
    get_performance_preset,
    recommend_performance_preset,
)
from .personality import RookiPersonality
from .practice_board import THEMES as BOARD_THEMES, TIME_CONTROLS
from .personality_profiles import ProfileManager
from .settings import (
    RookiSettings,
    discover_sample_profiles,
    discover_stockfish,
    discover_vosk_model,
    write_env_updates,
)
from .sound_fx import ChessSoundEffects
from .stockfish_engine import StockfishEngine
from .stream_chat import ChatMessage, StreamChatManager
from .stream_overlay import OverlayState, create_overlay_server
from .stream_smoke import run_smoke
from .theme import (
    AnimatedAvatarCanvas,
    RookiPalette,
    apply_rooki_ttk_style,
    apply_rooki_window_icon,
    bind_button_hover,
    make_checkered_bar,
)
from .voice import SpeechOutput, edge_tts_available, list_microphones, list_tts_voices


class RookiControlCenter:
    """Tabbed dark-mode Tkinter launcher for all Rooki subsystems."""

    def __init__(self) -> None:
        self.settings = RookiSettings.load()
        self.memory = RookiMemory()
        self.personality = RookiPersonality(memory=self.memory)
        self._children: list[subprocess.Popen] = []
        self._chat_manager: StreamChatManager | None = None
        self._preview_speech: SpeechOutput | None = None
        self._studio_speech: SpeechOutput | None = None
        self._preview_overlay_state: OverlayState | None = None
        self.highlights = HighlightLogger()
        self._profile_manager = ProfileManager(
            initial_profile=getattr(self.settings, "personality_profile", "normal"),
            default_evil_duration_seconds=getattr(self.settings, "evil_mode_duration_seconds", 120.0),
            personality=self.personality,
        )
        self._preview_overlay_server = None
        self._preview_overlay_port: int | None = None

    def _ensure_preview_overlay(self, port: int) -> bool:
        """Start a local preview OBS overlay server if nothing is already listening on `port`."""
        if self._preview_overlay_server is not None and self._preview_overlay_port == port:
            return True
        self._stop_preview_overlay()
        try:
            state = OverlayState()
            state.update(
                status="Live Preview",
                message="Hey chat! Rooki's 2.5D Anime VTuber overlay is online!",
                mood="happy",
                emotion="amused",
                low_effects=self.settings.low_effects_mode,
                reduced_motion=self.settings.reduced_motion,
                potato_mode=self.settings.potato_mode,
                overlay_target_fps=self.settings.overlay_target_fps,
            )
            server = create_overlay_server(state, port=port)
            threading.Thread(
                target=server.serve_forever,
                name="rooki-preview-overlay",
                daemon=True,
            ).start()
            self._preview_overlay_state = state
            self._preview_overlay_server = server
            self._preview_overlay_port = port
            return True
        except OSError:
            # Port is already served by an active Practice Board or Vision session — great!
            return False

    def _stop_preview_overlay(self) -> None:
        if self._preview_overlay_server is not None:
            try:
                self._preview_overlay_server.shutdown()
                self._preview_overlay_server.server_close()
            except Exception:
                pass
            self._preview_overlay_server = None
            self._preview_overlay_state = None
            self._preview_overlay_port = None

    def _spawn_module(
        self,
        module: str,
        *extra_args: str,
        on_failure=None,
    ) -> subprocess.Popen:
        cmd = [sys.executable, "-m", module, *extra_args]
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8:replace"
        log_dir = Path("logs")
        log_dir.mkdir(parents=True, exist_ok=True)
        short = module.rsplit(".", 1)[-1]
        log_path = log_dir / f"{short}_last.log"
        log_handle = open(log_path, "w", encoding="utf-8", errors="replace")
        proc = subprocess.Popen(
            cmd,
            env=env,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )
        self._children.append(proc)

        def _watch() -> None:
            try:
                rc = proc.wait()
            finally:
                try:
                    log_handle.close()
                except Exception:
                    pass
            if rc != 0 and callable(on_failure):
                try:
                    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                    tail = "\n".join(lines[-12:]).strip() or f"Process exited with code {rc}."
                except Exception:
                    tail = f"Process exited with code {rc}."
                on_failure(module, rc, tail, log_path)

        threading.Thread(target=_watch, name=f"rooki-watch-{short}", daemon=True).start()
        return proc

    def run(self) -> None:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk

        p = RookiPalette
        root = tk.Tk()
        root.title("Rooki.exe v2.4 — AI Chess Companion & VTuber Studio")
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        win_w = min(1000, max(760, sw - 40))
        win_h = min(772, max(540, sh - 70))
        root.geometry(f"{win_w}x{win_h}")
        root.minsize(min(720, win_w), min(500, win_h))
        root.configure(bg=p.BG_DARK)
        apply_rooki_window_icon(root, tk)
        apply_rooki_ttk_style(root, ttk)

        # Header with Rooki signature colors & live status pills
        header = tk.Frame(root, bg=p.BG_HEADER, padx=16, pady=10)
        header.pack(fill="x")
        header_icon_img = None
        icon_path = AVATAR_ASSETS_DIR / "rooki_icon.png"
        if icon_path.is_file():
            try:
                header_icon_img = load_smooth_tk_image(icon_path, 52, tk)
                icon_lbl = tk.Label(header, image=header_icon_img, bg=p.BG_HEADER, bd=0)
                icon_lbl.image = header_icon_img  # type: ignore[attr-defined]
                icon_lbl.pack(side="left", padx=(0, 10))
            except Exception:
                header_icon_img = None
        title_box = tk.Frame(header, bg=p.BG_HEADER)
        title_box.pack(side="left")
        tk.Label(
            title_box, text="♟  ROOKI.exe  —  AI Chess & VTuber Studio",
            bg=p.BG_HEADER, fg=p.TEXT, font=("Segoe UI", 13, "bold"), anchor="w",
        ).pack(anchor="w")
        tk.Label(
            title_box, text="16-Sprite Living PNGTuber  •  1-Click Solo / Stream  •  Potato-PC Ready & Human Voice",
            bg=p.BG_HEADER, fg=p.LAVENDER, font=("Segoe UI", 8), anchor="w",
        ).pack(anchor="w")

        pills_box = tk.Frame(header, bg=p.BG_HEADER)
        pills_box.pack(side="right")
        has_cal = bool(self.settings.samples_paths and Path(self.settings.samples_paths[0]).is_file())
        cal_pill_var = tk.StringVar(value=("✓ Board Calibrated" if has_cal else "○ Not Calibrated"))
        voice_pill_var = tk.StringVar(
            value=("✨ Expressive Neural" if edge_tts_available() else "🎙 Warm Human Voice")
        )
        perf_preset_obj = get_performance_preset(self.settings.performance_preset)
        perf_pill_var = tk.StringVar(value=perf_preset_obj.label)
        persona_pill_var = tk.StringVar(
            value=("😈 Evil Rooki" if self._profile_manager.is_evil else "🌸 Rooki")
        )
        obs_pill_var = tk.StringVar(value="○ OBS Off")

        persona_pill = tk.Label(
            pills_box, textvariable=persona_pill_var,
            bg=(p.EVIL if self._profile_manager.is_evil else p.SEC_BTN), fg=p.TEXT,
            font=("Segoe UI", 8, "bold"), padx=8, pady=3,
        )
        persona_pill.pack(side="left", padx=3)
        perf_pill = tk.Label(
            pills_box, textvariable=perf_pill_var,
            bg=(p.GOLD_BTN if self.settings.potato_mode else p.SKY_BTN), fg=p.GOLD_SOFT,
            font=("Segoe UI", 8, "bold"), padx=8, pady=3,
        )
        perf_pill.pack(side="left", padx=3)
        cal_pill = tk.Label(
            pills_box, textvariable=cal_pill_var,
            bg=(p.EMERALD if has_cal else p.SEC_BTN), fg=p.TEXT,
            font=("Segoe UI", 8, "bold"), padx=8, pady=3,
        )
        cal_pill.pack(side="left", padx=3)
        tk.Label(
            pills_box, textvariable=voice_pill_var, bg=p.VIOLET, fg=p.TEXT,
            font=("Segoe UI", 8, "bold"), padx=8, pady=3,
        ).pack(side="left", padx=3)
        obs_pill = tk.Label(
            pills_box, textvariable=obs_pill_var, bg=p.SEC_BTN, fg=p.TEXT_MUTED,
            font=("Segoe UI", 8, "bold"), padx=8, pady=3,
        )
        obs_pill.pack(side="left", padx=(3, 0))

        # Signature Rooki chessboard hairline accent right beneath the header
        make_checkered_bar(root, tk, height=5).pack(fill="x")

        notebook = ttk.Notebook(root)
        notebook.pack(fill="both", expand=True, padx=10, pady=6)

        def _make_scrollable_tab(nb, title: str, *, pad_x: int = 12, pad_y: int = 10):
            outer = tk.Frame(nb, bg=p.BG_PANEL)
            canvas = tk.Canvas(outer, bg=p.BG_PANEL, highlightthickness=0, bd=0)
            vbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
            inner = tk.Frame(canvas, bg=p.BG_PANEL, padx=pad_x, pady=pad_y)
            win_id = canvas.create_window((0, 0), window=inner, anchor="nw")
            canvas.configure(yscrollcommand=vbar.set)
            canvas.pack(side="left", fill="both", expand=True)
            vbar.pack(side="right", fill="y")

            def _on_inner_cfg(_e=None) -> None:
                canvas.configure(scrollregion=canvas.bbox("all"))

            def _on_canvas_cfg(e) -> None:
                canvas.itemconfigure(win_id, width=e.width)

            def _on_wheel(e) -> None:
                if canvas.winfo_exists():
                    delta = -1 * int(e.delta / 120) if e.delta else 0
                    if delta:
                        canvas.yview_scroll(delta, "units")

            inner.bind("<Configure>", _on_inner_cfg)
            canvas.bind("<Configure>", _on_canvas_cfg)
            canvas.bind("<Enter>", lambda _e: canvas.bind_all("<MouseWheel>", _on_wheel))
            canvas.bind("<Leave>", lambda _e: canvas.unbind_all("<MouseWheel>"))
            nb.add(outer, text=title)
            return inner

        tab_play = _make_scrollable_tab(notebook, "  🏠 Play & Vision  ")
        tab_studio = _make_scrollable_tab(notebook, "  🎬 OBS & VTuber Studio  ")
        tab_chat = _make_scrollable_tab(notebook, "  💬 Stream Chat  ", pad_y=8)
        tab_setup = _make_scrollable_tab(notebook, "  ⚙ Setup & Voice  ")
        tab_health = _make_scrollable_tab(notebook, "  🩺 Health & Memory  ")

        status_bar_var = tk.StringVar(
            value="Ready — Pick 'Play Solo' for casual chess, or 'Go Live Stream Chess' / OBS Studio for streaming!"
        )

        # Shared Quick-Play / Studio variables
        diff_var = tk.StringVar(
            value=self.settings.difficulty
            if self.settings.difficulty in {d.value for d in DifficultyLevel}
            else "casual"
        )
        clock_var = tk.StringVar(
            value=self.settings.time_control
            if self.settings.time_control in TIME_CONTROLS
            else "unlimited"
        )
        board_theme_var = tk.StringVar(
            value=self.settings.practice_board_theme
            if self.settings.practice_board_theme in BOARD_THEMES
            else "rooki_plum"
        )
        sfx_var = tk.BooleanVar(value=self.settings.sfx_enabled)
        obs_theme_var = tk.StringVar(
            value=self.settings.obs_theme if self.settings.obs_theme in {"neon", "cozy", "minimal"} else "neon"
        )
        comm_style_var = tk.StringVar(
            value=self.settings.commentary_style
            if self.settings.commentary_style in {"entertainer", "balanced", "coach"}
            else "entertainer"
        )

        def _refresh_obs_badges() -> None:
            running = self._preview_overlay_server is not None
            port = self.settings.obs_overlay_port
            if running:
                obs_pill_var.set(f"● OBS LIVE :{port}")
                obs_pill.configure(bg=p.EMERALD, fg="#ffffff")
            else:
                obs_pill_var.set("○ OBS Off")
                obs_pill.configure(bg=p.SEC_BTN, fg=p.TEXT_MUTED)

        # ── TAB 1: PLAY & VISION (EFFORTLESS FOR SOLO, STREAMERS & POTATO PCs) ─
        hw_info = detect_hardware()
        rec_preset = recommend_performance_preset(hw_info)
        perf_card = tk.Frame(
            tab_play, bg="#201836", padx=14, pady=9,
            highlightthickness=1, highlightbackground="#3f2e66",
        )
        perf_card.pack(fill="x", pady=(0, 10))
        perf_top = tk.Frame(perf_card, bg="#201836")
        perf_top.pack(fill="x")
        tk.Label(
            perf_top,
            text=f"⚡ QUICK SETUP & PC PERFORMANCE  ({hw_info.summary} • Recommended: {rec_preset.label})",
            bg="#201836", fg="#fde68a", font=("Segoe UI", 8, "bold"), anchor="w",
        ).pack(side="left")
        perf_desc_var = tk.StringVar(value=get_performance_preset(self.settings.performance_preset).description)
        perf_btns_row = tk.Frame(perf_card, bg="#201836")
        perf_btns_row.pack(fill="x", pady=(6, 4))
        preset_buttons: dict[str, tk.Button] = {}

        def _apply_preset_ui(preset_key: str) -> None:
            applied = apply_performance_preset(self.settings, preset_key, hw=hw_info)
            self.settings.save()
            perf_pill_var.set(applied.label)
            perf_pill.configure(bg=("#b45309" if applied.potato_mode else "#1d4ed8"))
            perf_desc_var.set(applied.description)
            for k, b in preset_buttons.items():
                active = k == applied.name
                b.configure(
                    bg=("#b45309" if (active and k == "potato") else ("#1d4ed8" if active else "#312550")),
                    fg="#ffffff" if active else "#c4b5dc",
                )
            if self._preview_overlay_state is not None:
                self._preview_overlay_state.update(
                    low_effects=self.settings.low_effects_mode,
                    potato_mode=self.settings.potato_mode,
                    overlay_target_fps=self.settings.overlay_target_fps,
                )
            try:
                low_fx_var.set(self.settings.low_effects_mode)
                hide_prev_var.set(self.settings.hide_preview)
                refresh_obs_urls()
            except Exception:
                pass
            status_bar_var.set(
                f"Applied {applied.label}: {applied.stockfish_threads}T/{applied.stockfish_hash_mb}MB engine, "
                f"{applied.vision_fps} FPS vision, {applied.overlay_target_fps} FPS OBS!"
            )

        def _one_click_auto_setup() -> None:
            found_sf = discover_stockfish()
            found_vosk = discover_vosk_model()
            found_profs = discover_sample_profiles()
            if found_sf is not None:
                self.settings.stockfish_path = str(found_sf)
                try:
                    sf_var.set(str(found_sf))
                except Exception:
                    pass
            if found_vosk is not None:
                self.settings.vosk_model_path = str(found_vosk)
                try:
                    vosk_var.set(str(found_vosk))
                except Exception:
                    pass
            if found_profs:
                self.settings.samples_paths = [str(found_profs[0])]
                try:
                    profile_var.set(str(found_profs[0]))
                    cal_pill_var.set("✓ Board Calibrated")
                    cal_pill.configure(bg="#15803d")
                except Exception:
                    pass
            if not Path(".env").is_file() and Path(".env.example").is_file():
                try:
                    Path(".env").write_text(Path(".env.example").read_text(encoding="utf-8"), encoding="utf-8")
                except OSError:
                    pass
            applied = apply_performance_preset(self.settings, "auto", hw=hw_info)
            self.settings.save()
            _apply_preset_ui(applied.name)
            summary_lines = [
                f"• Hardware: {hw_info.summary} -> {applied.label}",
                f"• Chess Engine: {'Stockfish Ready' if found_sf else 'Local Strategy Ready (no Stockfish needed)'}",
                f"• Voice: {'Expressive Neural TTS Ready' if edge_tts_available() else 'Warm Local Human Voice Ready'}",
                f"• Offline Mic Commands (Vosk): {'Found' if found_vosk else 'Optional (not required)'}",
                f"• Vision Calibration: {found_profs[0].name if found_profs else 'Optional (instant Solo Play needs zero calibration!)'}",
            ]
            messagebox.showinfo("1-Click Auto-Setup Complete!", "\n".join(summary_lines))

        for pk, plabel in (
            ("potato", "🥔 Potato PC"),
            ("balanced", "⚖ Balanced"),
            ("studio", "🚀 Studio Ultra"),
        ):
            is_cur = self.settings.performance_preset == pk
            btn = tk.Button(
                perf_btns_row, text=plabel, command=lambda k=pk: _apply_preset_ui(k),
                bg=("#b45309" if (is_cur and pk == "potato") else ("#1d4ed8" if is_cur else "#312550")),
                fg="#ffffff" if is_cur else "#c4b5dc",
                relief="flat", padx=10, pady=4, font=("Segoe UI", 8, "bold"),
            )
            btn.pack(side="left", padx=(0, 6))
            preset_buttons[pk] = btn

        tk.Button(
            perf_btns_row, text="✨ Auto-Detect PC", command=lambda: _apply_preset_ui("auto"),
            bg="#312550", fg="#f5f3ff", relief="flat", padx=9, pady=4, font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(0, 8))
        tk.Button(
            perf_btns_row, text="⚡ 1-Click Auto-Setup", command=_one_click_auto_setup,
            bg="#15803d", fg="#ffffff", relief="flat", padx=12, pady=4, font=("Segoe UI", 8, "bold"),
        ).pack(side="right")
        tk.Label(
            perf_card, textvariable=perf_desc_var, bg="#201836", fg="#9281b5",
            font=("Segoe UI", 8), anchor="w", justify="left",
        ).pack(fill="x")

        quick_card = tk.Frame(
            tab_play, bg="#201836", padx=14, pady=12,
            highlightthickness=1, highlightbackground="#3f2e66",
        )
        quick_card.pack(fill="x", pady=(0, 10))
        tk.Label(
            quick_card, text="INSTANT CHESS — WORKS FOR CASUAL SOLO PLAY OR LIVE STREAMING",
            bg="#201836", fg="#6ee7b7", font=("Segoe UI", 9, "bold"), anchor="w",
        ).pack(fill="x")

        quick_opts = tk.Frame(quick_card, bg="#201836")
        quick_opts.pack(fill="x", pady=(6, 10))
        tk.Label(quick_opts, text="Skill:", bg="#201836", fg="#c4b5dc", font=("Segoe UI", 9)).pack(side="left")
        ttk.Combobox(
            quick_opts, textvariable=diff_var, state="readonly", width=11,
            values=tuple(d.value for d in DifficultyLevel),
        ).pack(side="left", padx=(4, 10))
        tk.Label(quick_opts, text="Clock:", bg="#201836", fg="#c4b5dc", font=("Segoe UI", 9)).pack(side="left")
        ttk.Combobox(
            quick_opts, textvariable=clock_var, state="readonly", width=10,
            values=tuple(TIME_CONTROLS.keys()),
        ).pack(side="left", padx=(4, 10))
        tk.Label(quick_opts, text="Board:", bg="#201836", fg="#c4b5dc", font=("Segoe UI", 9)).pack(side="left")
        ttk.Combobox(
            quick_opts, textvariable=board_theme_var, state="readonly", width=11,
            values=tuple(BOARD_THEMES.keys()),
        ).pack(side="left", padx=(4, 8))
        tk.Label(quick_opts, text="Talk:", bg="#201836", fg="#c4b5dc", font=("Segoe UI", 9)).pack(side="left")
        ttk.Combobox(
            quick_opts, textvariable=comm_style_var, state="readonly", width=11,
            values=("entertainer", "balanced", "coach"),
        ).pack(side="left", padx=(4, 8))
        tk.Checkbutton(
            quick_opts, text="🔊 SFX", variable=sfx_var,
            bg="#201836", fg="#f5f3ff", selectcolor="#251c3d",
            activebackground="#201836", activeforeground="#fff", font=("Segoe UI", 9),
        ).pack(side="left", padx=(2, 0))

        quick_btns = tk.Frame(quick_card, bg="#201836")
        quick_btns.pack(fill="x")

        def _report_spawn_failure(module: str, rc: int, tail: str, log_path: Path) -> None:
            def _show() -> None:
                status_bar_var.set(f"{module} exited with error (code {rc}) — see {log_path}")
                messagebox.showerror(
                    f"Could Not Start {module}",
                    f"{module} stopped unexpectedly (exit code {rc}):\n\n{tail}\n\n"
                    f"Full log: {log_path}",
                )

            root.after(0, _show)

        def launch_practice(
            *,
            vision_target: bool = False,
            solo: bool = False,
            stream: bool = False,
            puzzles: bool = False,
        ) -> None:
            self._save_current_settings()
            if stream or self.settings.obs_overlay_enabled:
                self._stop_preview_overlay()
                _refresh_obs_badges()
            args: list[str] = [
                "--theme", board_theme_var.get(),
                "--difficulty", diff_var.get(),
                "--clock", clock_var.get(),
            ]
            if vision_target:
                args.append("--vision-target")
            elif puzzles:
                args.append("--puzzles")
                if not self.settings.obs_overlay_enabled:
                    args.append("--solo")
            elif solo:
                args.append("--solo")
            elif stream:
                args.append("--stream")
            self._spawn_module("rooki.practice_board", *args, on_failure=_report_spawn_failure)
            if vision_target:
                status_bar_var.set("Launched Local Vision Target Board!")
            elif puzzles:
                status_bar_var.set("Launched Tactical Chess Puzzle Trainer! Solve tactics to earn XP!")
            elif stream:
                status_bar_var.set(
                    f"Launched Stream Chess! OBS ready at http://127.0.0.1:{self.settings.obs_overlay_port}/overlay"
                )
            else:
                status_bar_var.set("Launched Solo Chess vs Rooki (clean offline mode, no stream clutter)!")

        def open_obs_url(endpoint: str) -> None:
            self._save_current_settings()
            port = self.settings.obs_overlay_port
            started = self._ensure_preview_overlay(port)
            _refresh_obs_badges()
            url = f"http://127.0.0.1:{port}{endpoint}"
            webbrowser.open(url)
            status_bar_var.set(
                f"Started live preview OBS server & opened {url}"
                if started
                else f"Opened active OBS overlay at {url}"
            )

        tk.Button(
            quick_btns, text="🎮  Play Solo vs Rooki",
            command=lambda: launch_practice(solo=True),
            bg="#15803d", fg="#ffffff", activebackground="#16a34a", relief="flat",
            font=("Segoe UI", 9, "bold"), padx=12, pady=9,
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            quick_btns, text="🧩  Tactical Puzzles",
            command=lambda: launch_practice(puzzles=True),
            bg="#b45309", fg="#ffffff", activebackground="#d97706", relief="flat",
            font=("Segoe UI", 9, "bold"), padx=11, pady=9,
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            quick_btns, text="📡  Go Live Stream",
            command=lambda: launch_practice(stream=True),
            bg="#7c3aed", fg="#ffffff", activebackground="#9333ea", relief="flat",
            font=("Segoe UI", 9, "bold"), padx=12, pady=9,
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            quick_btns, text="🎬  OBS Studio",
            command=lambda: notebook.select(tab_studio),
            bg="#7c3aed", fg="#ffffff", activebackground="#9333ea", relief="flat",
            font=("Segoe UI", 9, "bold"), padx=10, pady=9,
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            quick_btns, text="🎯  Vision Target",
            command=lambda: launch_practice(vision_target=True),
            bg="#312550", fg="#ffffff", activebackground="#42326b", relief="flat",
            font=("Segoe UI", 9, "bold"), padx=10, pady=9,
        ).pack(side="left")

        # ── TAB 2: OBS & VTUBER STUDIO (1-CLICK STREAMER KIT) ─────────────────
        import random
        import time as _time

        studio_wrap = tk.Frame(tab_studio, bg=p.BG_PANEL)
        studio_wrap.pack(fill="both", expand=True)

        # Left pane: Living 16-Sprite 2D Anime Rook VTuber Stage (click Rooki for headpats!)
        studio_left = tk.Frame(
            studio_wrap, bg=p.BG_HEADER, highlightbackground=p.VIOLET,
            highlightthickness=2, padx=14, pady=12,
        )
        studio_left.pack(side="left", fill="y", padx=(0, 12))

        studio_sprites = load_avatar_sprites(tk, size=220)
        root._studio_sprites = studio_sprites  # type: ignore[attr-defined]

        tk.Label(
            studio_left, text="🎀 2D ANIME ROOK VTUBER (CLICK TO PAT!)", bg=p.BG_HEADER, fg=p.LAVENDER,
            font=("Segoe UI", 9, "bold"),
        ).pack(pady=(0, 6))

        studio_state = {
            "base": "idle",
            "speaking": False,
            "lip_mouth": "closed",
            "lip_rms": 0.0,
            "next_blink": _time.monotonic() + random.uniform(2.4, 4.4),
            "blink_until": 0.0,
            "winking": False,
            "pat_until": 0.0,
        }
        _STUDIO_EMOTIONS = {
            "idle": ("happy", "amused", "Cheerful Idle"),
            "happy": ("happy", "amused", "Happy Smile"),
            "excited": ("excited", "excited", "Starry-Eyed Hype!"),
            "smug": ("smug", "confident", "Smug / Plotting"),
            "smug_talk": ("smug", "confident", "Smug Banter"),
            "surprised": ("dramatic", "surprised", "Surprised!"),
            "angry": ("angry", "angry", "Fired Up!"),
            "cry": ("heartbreak", "disappointed", "Teary Heartbreak"),
            "blush": ("shy", "shy", "Shy Blush"),
            "blink": ("happy", "amused", "Happy Blink"),
            "wink": ("wink", "wink", "Playful Wink!"),
            "evil": ("evil", "evil", "Evil Rooki!"),
        }

        def _studio_canvas_pat() -> None:
            studio_state["pat_until"] = _time.monotonic() + 2.0
            studio_expr_var.set("Mood: Shy Blush (Headpat!)")
            if self._preview_overlay_state is not None:
                self._preview_overlay_state.update(mood="shy", emotion="shy", active_effects=["hearts"], motion_energy=0.6)
            status_bar_var.set("💕 Headpat! Rooki is blushing with hearts!")

        studio_avatar: AnimatedAvatarCanvas | None = None
        if studio_sprites:
            studio_avatar = AnimatedAvatarCanvas(
                studio_left, tk, studio_sprites, size=220, bg=p.BG_STAGE, on_headpat=_studio_canvas_pat,
            )
            studio_avatar.canvas.pack(pady=4)
        else:
            tk.Label(studio_left, text="(Avatar sprites missing)", bg=p.BG_HEADER, fg=p.TEXT, width=26, height=11).pack(pady=4)

        studio_expr_var = tk.StringVar(value="Mood: Cheerful Idle (16 Sprites • Auto-Blink/Wink)")
        tk.Label(studio_left, textvariable=studio_expr_var, bg=p.BG_HEADER, fg=p.EMERALD_TEXT, font=("Segoe UI", 8, "bold")).pack(pady=(4, 6))

        def set_studio_expr(key: str) -> None:
            studio_state["base"] = key
            mood, emo, label = _STUDIO_EMOTIONS.get(key, ("happy", "amused", key.title()))
            studio_expr_var.set(f"Mood: {label}")
            if studio_avatar is not None:
                studio_avatar.update_frame(
                    key,
                    speaking=studio_state["speaking"],
                    rms=float(studio_state["lip_rms"]),
                    mood=mood,
                    evil=(self._profile_manager.is_evil or key == "evil"),
                )
            if self._preview_overlay_state is not None:
                self._preview_overlay_state.update(mood=mood, emotion=emo)

        expr_grid = tk.Frame(studio_left, bg=p.BG_HEADER)
        expr_grid.pack(fill="x", pady=(2, 6))
        for idx, (k, txt) in enumerate((
            ("idle", "😊 Idle"), ("excited", "⭐ Hype"), ("smug", "😏 Smug"),
            ("surprised", "😱 Shock"), ("angry", "💢 Angry"), ("cry", "🥺 Cry"),
            ("blush", "🌷 Blush"), ("happy", "😄 Talk"), ("blink", "😌 Blink"),
            ("wink", "😉 Wink"), ("smug_talk", "🗣 Smug"), ("evil", "😈 Evil"),
        )):
            b_bg = p.EVIL if k == "evil" else p.SEC_BTN
            b_hov = p.EVIL_HOVER if k == "evil" else p.VIOLET_HOVER
            eb = tk.Button(
                expr_grid, text=txt, command=lambda kk=k: set_studio_expr(kk),
                bg=b_bg, fg="#fff", activebackground=b_hov,
                relief="flat", padx=5, pady=4, font=("Segoe UI", 8, "bold"),
            )
            eb.grid(row=idx // 3, column=idx % 3, sticky="ew", padx=2, pady=2)
            bind_button_hover(eb, b_bg, b_hov)
        for c in range(3):
            expr_grid.columnconfigure(c, weight=1)

        # Normal / Evil Rooki persona switcher + Headpat button
        persona_row = tk.Frame(studio_left, bg=p.BG_HEADER)
        persona_row.pack(fill="x", pady=(4, 2))
        evil_btn_var = tk.StringVar(value="😈 Evil: OFF")

        def _sync_persona_ui() -> None:
            is_evil = self._profile_manager.is_evil
            rem = self._profile_manager.remaining_seconds()
            if is_evil and rem is not None:
                evil_btn_var.set(f"😈 Evil: ON ({int(rem)}s)")
                persona_pill_var.set(f"😈 Evil ({int(rem)}s)")
            else:
                evil_btn_var.set("😈 Evil: ON" if is_evil else "😈 Evil: OFF")
                persona_pill_var.set("😈 Evil Rooki" if is_evil else "🌸 Rooki")
            evil_toggle_btn.configure(bg=(p.EVIL if is_evil else p.SEC_BTN))
            persona_pill.configure(bg=(p.EVIL if is_evil else p.SEC_BTN))
            if self._preview_overlay_state is not None:
                self._profile_manager.bind(overlay_state=self._preview_overlay_state)

        def _toggle_evil_persona() -> None:
            prof = self._profile_manager.toggle()
            set_studio_expr("evil" if prof.name == "evil" else "idle")
            _sync_persona_ui()
            status_bar_var.set(f"Persona switched to {prof.display_name}!")

        def _timed_evil_persona() -> None:
            prof = self._profile_manager.activate_timed_evil()
            set_studio_expr("evil")
            _sync_persona_ui()
            status_bar_var.set(f"Timed {prof.display_name} activated (auto-returns to Normal)!")

        def _studio_headpat() -> None:
            set_studio_expr("blush")
            if studio_avatar is not None:
                studio_avatar.spawn_burst("♥", p.MOOD_GLOW["blush"], count=7)
            _studio_canvas_pat()

        evil_toggle_btn = tk.Button(
            persona_row, textvariable=evil_btn_var, command=_toggle_evil_persona,
            bg=p.SEC_BTN, fg="#fff", relief="flat", padx=6, pady=4, font=("Segoe UI", 8, "bold"), cursor="hand2",
        )
        evil_toggle_btn.pack(side="left", fill="x", expand=True, padx=(0, 3))
        evil_toggle_btn.bind(
            "<Enter>",
            lambda _e: evil_toggle_btn.configure(bg=(p.EVIL_HOVER if self._profile_manager.is_evil else p.SEC_HOVER)),
            add="+",
        )
        evil_toggle_btn.bind(
            "<Leave>",
            lambda _e: evil_toggle_btn.configure(bg=(p.EVIL if self._profile_manager.is_evil else p.SEC_BTN)),
            add="+",
        )
        tk.Button(
            persona_row, text="⏱ 2m Evil", command=_timed_evil_persona,
            bg=p.DANGER, fg="#fff", relief="flat", padx=6, pady=4, font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(0, 3))
        tk.Button(
            persona_row, text="💕 Pat", command=_studio_headpat,
            bg="#be185d", fg="#fff", relief="flat", padx=6, pady=4, font=("Segoe UI", 8, "bold"),
        ).pack(side="left")

        def _studio_tick() -> None:
            if not root.winfo_exists():
                return
            if self._profile_manager.check_expiry():
                set_studio_expr("idle")
                _sync_persona_ui()
                status_bar_var.set("Timed Evil Rooki ended — returned to Normal Rooki!")
            elif self._profile_manager.is_evil and self._profile_manager.remaining_seconds() is not None:
                _sync_persona_ui()
            now = _time.monotonic()
            base = studio_state["base"]
            is_ev = self._profile_manager.is_evil or base == "evil"
            speaking = studio_state["speaking"]
            patting = now < studio_state["pat_until"]
            if now >= studio_state["next_blink"]:
                studio_state["blink_until"] = now + 0.14
                studio_state["winking"] = (not is_ev) and (random.random() < 0.10)
                studio_state["next_blink"] = now + random.uniform(2.8, 5.2)
            blinking = (base == "idle") and (now < studio_state["blink_until"]) and not studio_state["winking"]
            winking = (base == "idle") and (now < studio_state["blink_until"]) and studio_state["winking"]
            if patting:
                sp = "blush"
            elif speaking:
                lip_m = studio_state.get("lip_mouth", "closed")
                if base in {"excited", "angry", "cry"}:
                    sp = base
                elif base in {"smug", "smug_talk"}:
                    sp = "smug_talk" if lip_m == "wide_open" else ("smug_half" if lip_m == "half_open" else "smug")
                elif is_ev:
                    sp = "evil_talk" if lip_m == "wide_open" else ("evil_half" if lip_m == "half_open" else "evil")
                elif lip_m == "wide_open":
                    sp = "happy"
                elif lip_m == "half_open" and "mouth_half" in studio_sprites:
                    sp = "mouth_half"
                else:
                    sp = base if base in studio_sprites else "idle"
            else:
                if blinking:
                    sp = "blink"
                elif winking:
                    sp = "wink"
                else:
                    sp = base if base in studio_sprites else "idle"
            studio_left.configure(highlightbackground=(p.EVIL_GLOW if is_ev else (p.ORCHID if speaking else p.VIOLET)))
            if studio_avatar is not None:
                studio_avatar.update_frame(
                    sp,
                    speaking=speaking,
                    rms=float(studio_state["lip_rms"]),
                    mood=("blush" if patting else base),
                    evil=is_ev,
                    now=now,
                )
            root.after(45 if speaking else 95, _studio_tick)

        root.after(95, _studio_tick)

        # Right pane: OBS Browser Sources + 1-Click Copy + Live Shoutout Puppet
        studio_right = tk.Frame(studio_wrap, bg=p.BG_PANEL)
        studio_right.pack(side="left", fill="both", expand=True)

        obs_ctrl = tk.Frame(
            studio_right, bg="#201836", padx=14, pady=12,
            highlightthickness=1, highlightbackground=p.BORDER,
        )
        obs_ctrl.pack(fill="x", pady=(0, 10))
        tk.Label(
            obs_ctrl, text="1. OBS STUDIO BROWSER SOURCES (1-CLICK COPY — ZERO MANUAL TYPING)",
            bg="#201836", fg="#6ee7b7", font=("Segoe UI", 9, "bold"), anchor="w",
        ).pack(fill="x", pady=(0, 6))

        srv_row = tk.Frame(obs_ctrl, bg="#201836")
        srv_row.pack(fill="x", pady=(0, 8))

        def start_studio_obs() -> None:
            self._save_current_settings()
            port = self.settings.obs_overlay_port
            started = self._ensure_preview_overlay(port)
            _refresh_obs_badges()
            status_bar_var.set(
                f"OBS Overlay Server LIVE on 127.0.0.1:{port}!"
                if started
                else f"OBS Overlay Server is already active on port {port}!"
            )

        def stop_studio_obs() -> None:
            self._stop_preview_overlay()
            _refresh_obs_badges()
            status_bar_var.set("Stopped Control Center preview OBS server.")

        def copy_all_obs_urls() -> None:
            start_studio_obs()
            refresh_obs_urls()
            bundle = (
                "ROOKI.exe OBS Browser Source Cheat Sheet:\n"
                f"1. Transparent 2.5D VTuber (512x512): {url_vars['avatar'].get()}\n"
                f"2. Full Stream HUD (780x190):         {url_vars['overlay'].get()}\n"
                f"3. Live Chessboard (560x560):         {url_vars['board'].get()}\n"
                f"4. Subtitles Bar (900x90):            {url_vars['captions'].get()}\n"
            )
            root.clipboard_clear()
            root.clipboard_append(bundle)
            status_bar_var.set("Copied all 4 OBS Browser Source URLs + sizes to clipboard!")

        def mark_studio_clip() -> None:
            m = self.highlights.record(
                "clip",
                "Manual stream highlight marked from Studio",
                note=shout_var.get().strip()[:100],
                triggered_by="creator",
            )
            if m is not None:
                status_bar_var.set(f"🎬 Clip bookmarked at [{m.elapsed_str}] -> {self.highlights.md_path}")

        tk.Button(
            srv_row, text="▶ Start OBS", command=start_studio_obs,
            bg="#15803d", fg="#fff", relief="flat", padx=8, pady=5, font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(0, 4))
        tk.Button(
            srv_row, text="■ Stop", command=stop_studio_obs,
            bg="#251c3d", fg="#fff", relief="flat", padx=8, pady=5, font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            srv_row, text="📋 Copy All 4", command=copy_all_obs_urls,
            bg="#1d4ed8", fg="#fff", relief="flat", padx=8, pady=5, font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            srv_row, text="🎬 Mark Clip", command=mark_studio_clip,
            bg="#7c3aed", fg="#fff", relief="flat", padx=8, pady=5, font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(0, 10))
        tk.Label(srv_row, text="OBS Theme:", bg="#201836", fg="#c4b5dc", font=("Segoe UI", 9)).pack(side="left")
        obs_theme_combo = ttk.Combobox(
            srv_row, textvariable=obs_theme_var, state="readonly", width=10,
            values=("neon", "cozy", "minimal"),
        )
        obs_theme_combo.pack(side="left", padx=(4, 10))
        low_fx_var = tk.BooleanVar(value=self.settings.low_effects_mode)
        reduced_motion_var = tk.BooleanVar(value=self.settings.reduced_motion)

        def _apply_avatar_perf_flags() -> None:
            self.settings.low_effects_mode = low_fx_var.get()
            self.settings.reduced_motion = reduced_motion_var.get()
            self.settings.save()
            if self._preview_overlay_state is not None:
                self._preview_overlay_state.update(
                    low_effects=self.settings.low_effects_mode,
                    reduced_motion=self.settings.reduced_motion,
                )
            refresh_obs_urls()

        tk.Checkbutton(
            srv_row, text="Low FX", variable=low_fx_var, command=_apply_avatar_perf_flags,
            bg="#201836", fg="#c4b5dc", selectcolor="#130e21", activebackground="#201836",
            activeforeground="#fff", font=("Segoe UI", 8),
        ).pack(side="left", padx=(0, 6))
        tk.Checkbutton(
            srv_row, text="Reduced Motion", variable=reduced_motion_var, command=_apply_avatar_perf_flags,
            bg="#201836", fg="#c4b5dc", selectcolor="#130e21", activebackground="#201836",
            activeforeground="#fff", font=("Segoe UI", 8),
        ).pack(side="left")

        url_vars: dict[str, tk.StringVar] = {
            "avatar": tk.StringVar(),
            "overlay": tk.StringVar(),
            "board": tk.StringVar(),
            "captions": tk.StringVar(),
        }

        def refresh_obs_urls(_event=None) -> None:
            p = self.settings.obs_overlay_port
            th = obs_theme_var.get()
            bth = board_theme_var.get()
            q_avatar: list[str] = []
            q_overlay: list[str] = []
            if th != "neon":
                q_overlay.append(f"theme={th}")
            if self.settings.potato_mode:
                q_avatar.append("potato=1")
                q_overlay.append("potato=1")
            elif low_fx_var.get():
                q_avatar.append("low_effects=1")
                q_overlay.append("low_effects=1")
            a_qs = ("?" + "&".join(q_avatar)) if q_avatar else ""
            o_qs = ("?" + "&".join(q_overlay)) if q_overlay else ""
            c_qs = "" if th == "neon" else f"?theme={th}"
            bqs = "" if bth == "rooki_plum" else f"?theme={bth}"
            url_vars["avatar"].set(f"http://127.0.0.1:{p}/avatar{a_qs}")
            url_vars["overlay"].set(f"http://127.0.0.1:{p}/overlay{o_qs}")
            url_vars["board"].set(f"http://127.0.0.1:{p}/board{bqs}")
            url_vars["captions"].set(f"http://127.0.0.1:{p}/captions{c_qs}")

        obs_theme_combo.bind("<<ComboboxSelected>>", refresh_obs_urls)
        refresh_obs_urls()

        def copy_obs_url(key: str, label: str) -> None:
            start_studio_obs()
            refresh_obs_urls()
            val = url_vars[key].get()
            root.clipboard_clear()
            root.clipboard_append(val)
            status_bar_var.set(f"Copied {label} URL to clipboard: {val} (paste into OBS Browser Source!)")

        def open_obs_key(key: str) -> None:
            refresh_obs_urls()
            th = obs_theme_var.get()
            bth = board_theme_var.get()
            qs = "" if th == "neon" else f"?theme={th}"
            bqs = "" if bth == "rooki_plum" else f"?theme={bth}"
            ep_map = {
                "avatar": "/avatar",
                "overlay": f"/overlay{qs}",
                "board": f"/board{bqs}",
                "captions": f"/captions{qs}",
            }
            open_obs_url(ep_map.get(key, "/overlay"))

        for key, label, rec_size in (
            ("avatar", "Transparent 2D VTuber", "512 × 512"),
            ("overlay", "Full Stream HUD", "780 × 190"),
            ("board", "Live Chessboard + Eval Bar", "560 × 560"),
            ("captions", "Subtitles Bar", "900 × 90"),
        ):
            row_f = tk.Frame(obs_ctrl, bg="#261d40", padx=8, pady=4)
            row_f.pack(fill="x", pady=2)
            tk.Label(
                row_f, text=f"{label}  ({rec_size})", bg="#261d40", fg="#f5f3ff",
                font=("Segoe UI", 8, "bold"), anchor="w",
            ).pack(fill="x")
            sub = tk.Frame(row_f, bg="#261d40")
            sub.pack(fill="x", pady=(2, 0))
            tk.Entry(
                sub, textvariable=url_vars[key], state="readonly",
                readonlybackground="#130e21", fg="#c084fc", font=("Consolas", 8), relief="flat",
            ).pack(side="left", fill="x", expand=True, padx=(0, 6))
            tk.Button(
                sub, text="📋 Copy", command=lambda k=key, l=label: copy_obs_url(k, l),
                bg="#1d4ed8", fg="#fff", relief="flat", padx=8, pady=2, font=("Segoe UI", 8, "bold"),
            ).pack(side="left", padx=(0, 4))
            tk.Button(
                sub, text="🌐 Open", command=lambda k=key: open_obs_key(k),
                bg="#7c3aed", fg="#fff", relief="flat", padx=8, pady=2, font=("Segoe UI", 8, "bold"),
            ).pack(side="left")

        # Live Stream Puppet / Shoutout Box
        puppet_card = tk.Frame(
            studio_right, bg="#201836", padx=14, pady=12,
            highlightthickness=1, highlightbackground=p.BORDER,
        )
        puppet_card.pack(fill="both", expand=True)
        tk.Label(
            puppet_card, text="2. LIVE VTUBER SHOUTOUT & VOICE TEST (SPEAKS + LIP-SYNCS ON OBS)",
            bg="#201836", fg="#c084fc", font=("Segoe UI", 9, "bold"), anchor="w",
        ).pack(fill="x")
        tk.Label(
            puppet_card,
            text="Type an intro, raid shoutout, or test line below — Rooki speaks with expressive human emotion, breath pacing, and live 2.5D animations in OBS!",
            bg="#201836", fg="#c4b5dc", font=("Segoe UI", 8), anchor="w", justify="left", wraplength=540,
        ).pack(fill="x", pady=(3, 8))

        shout_var = tk.StringVar(value="Hey chat! Ready to crush some chess tactics together? Let's make this game unforgettable!")
        shout_entry = tk.Entry(
            puppet_card, textvariable=shout_var, bg="#130e21", fg="#fff",
            insertbackground="#fff", relief="flat", font=("Segoe UI", 10),
        )
        shout_entry.pack(fill="x", ipady=6, pady=(0, 8))

        def speak_live_shoutout(_event=None, *, forced_mood: str | None = None, forced_line: str | None = None) -> None:
            line = (forced_line if forced_line is not None else shout_var.get()).strip()
            if not line:
                return
            self._save_current_settings()
            mood_tuple = _STUDIO_EMOTIONS.get(studio_state["base"], ("excited", "excited", "Happy"))
            use_mood = forced_mood or mood_tuple[0]
            if self._preview_overlay_state is not None:
                self._preview_overlay_state.update(
                    message=line, mood=use_mood, emotion=mood_tuple[1], status="Speaking"
                )
            try:
                def _on_spk(active: bool) -> None:
                    studio_state["speaking"] = active
                    if not active:
                        studio_state["lip_mouth"] = "closed"
                        studio_state["lip_rms"] = 0.0
                    if self._preview_overlay_state is not None:
                        self._preview_overlay_state.update(
                            avatar_state=("speaking" if active else "idle"),
                            status=("Speaking" if active else "Live Preview"),
                        )

                def _on_lip(lip) -> None:
                    studio_state["lip_mouth"] = lip.mouth
                    studio_state["lip_rms"] = float(lip.rms)
                    if self._preview_overlay_state is not None:
                        self._preview_overlay_state.update(lip_rms=lip.rms, lip_mouth=lip.mouth)

                # Reuse a single Studio SpeechOutput so rapid clicks interrupt cleanly instead of overlapping!
                if self._studio_speech is None:
                    self._studio_speech = SpeechOutput(
                        rate=self.settings.tts_rate,
                        volume=self.settings.tts_volume,
                        voice=self.settings.tts_voice or None,
                        pitch_semitones=self.settings.tts_pitch_semitones,
                        on_speaking_changed=_on_spk,
                        on_lipsync_changed=_on_lip,
                    )
                else:
                    self._studio_speech.interrupt()
                prof = self._profile_manager.active_profile
                self._studio_speech.set_voice_profile(
                    rate_delta_pct=prof.voice_rate_delta_pct,
                    pitch_delta_hz=prof.voice_pitch_delta_hz,
                    pitch_delta_st=prof.voice_pitch_delta_st,
                )
                studio_expr_var.set(f"Voice: {self._studio_speech.voice_name}")
                self._studio_speech.speak(line, use_mood)
                status_bar_var.set(f"Rooki speaking ({use_mood}) via {self._studio_speech.voice_name}!")
            except Exception as exc:
                messagebox.showerror("Voice Speak Failed", str(exc))

        def stop_studio_speech() -> None:
            if self._studio_speech is not None:
                self._studio_speech.interrupt()
            studio_state["speaking"] = False
            studio_state["lip_mouth"] = "closed"
            studio_state["lip_rms"] = 0.0
            status_bar_var.set("Stopped Studio speech playback.")

        def _preview_voice_emotion(expr_key: str, mood_name: str, sample_line: str) -> None:
            set_studio_expr(expr_key)
            shout_var.set(sample_line)
            speak_live_shoutout(forced_mood=mood_name, forced_line=sample_line)

        emo_voice_row = tk.Frame(puppet_card, bg="#201836")
        emo_voice_row.pack(fill="x", pady=(0, 8))
        tk.Label(
            emo_voice_row, text="🎭 Voice Emotions:", bg="#201836", fg="#9281b5", font=("Segoe UI", 8, "bold")
        ).pack(side="left", padx=(0, 6))
        for lbl, ek, md, txt in (
            ("✨ Excited", "excited", "excited", "OH! Wait— did you just see that fork?! Checkmate is right there!"),
            ("😏 Smug", "smug", "smug", "Honestly? That move was completely calculated. You walked right into my trap."),
            ("😱 Shocked", "surprised", "surprised", "WAIT— what was that move?! Hold on, let me double-check the board!"),
            ("🥺 Gentle", "cry", "heartbreak", "Nooo... I really blundered my rook there... okay, deep breath, we fight on."),
            ("💢 Fired Up", "angry", "angry", "Excuse me?! You just took my favorite piece! Alright, gloves are OFF!"),
            ("🌷 Shy", "blush", "shy", "Psst... thank you so much, chat. That was actually really sweet of you."),
        ):
            tk.Button(
                emo_voice_row, text=lbl,
                command=lambda e=ek, m=md, t=txt: _preview_voice_emotion(e, m, t),
                bg="#312550", fg="#f5f3ff", relief="flat", padx=6, pady=3, font=("Segoe UI", 8),
            ).pack(side="left", padx=2)

        shout_entry.bind("<Return>", speak_live_shoutout)
        p_btns = tk.Frame(puppet_card, bg="#201836")
        p_btns.pack(fill="x")
        tk.Button(
            p_btns, text="🎙  Speak Live + Lip-Sync", command=speak_live_shoutout,
            bg=p.EMERALD, fg="#fff", relief="flat", padx=12, pady=7, font=("Segoe UI", 9, "bold"),
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            p_btns, text="🔇 Stop", command=stop_studio_speech,
            bg=p.DANGER, fg="#fff", relief="flat", padx=9, pady=7, font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            p_btns, text="🎉 Raid Shoutout",
            command=lambda: (shout_var.set("WHOA! Welcome raiders! Grab a seat, we're playing chaotic chess!"), speak_live_shoutout()),
            bg="#7c3aed", fg="#fff", relief="flat", padx=10, pady=7, font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            p_btns, text="👋 Intro",
            command=lambda: (set_studio_expr("excited"), shout_var.set("Welcome back chat! Rooki is locked in with shiny rook crown vibes!"), speak_live_shoutout()),
            bg="#312550", fg="#fff", relief="flat", padx=9, pady=7, font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(0, 6))

        # Built-in Offline VTuber Streamer Soundboard
        studio_sfx = ChessSoundEffects(enabled=True, volume=0.80)

        def headpat_rooki() -> None:
            set_studio_expr("blush")
            studio_sfx.play("sparkle")
            shout_var.set(self.personality.blush_reaction())
            speak_live_shoutout()

        tk.Button(
            p_btns, text="💕 Headpat",
            command=headpat_rooki,
            bg="#be185d", fg="#fff", relief="flat", padx=9, pady=7, font=("Segoe UI", 8, "bold"),
        ).pack(side="left")

        sb_bar = tk.Frame(puppet_card, bg="#201836")
        sb_bar.pack(fill="x", pady=(10, 0))
        tk.Label(sb_bar, text="🎛 Soundboard:", bg="#201836", fg="#fde68a", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 6))

        def fire_sfx(kind: str, expr_key: str) -> None:
            studio_sfx.play(kind)
            set_studio_expr(expr_key)
            status_bar_var.set(f"Triggered soundboard SFX: {kind}")

        for lbl, skind, ekey, bgc in (
            ("✨ Sparkle", "sparkle", "excited", "#7c3aed"),
            ("🎉 Hype", "hype", "excited", "#7c3aed"),
            ("🎺 Blunder", "blunder_trombone", "cry", "#9f1239"),
            ("🥁 Drumroll", "drumroll", "smug", "#1d4ed8"),
            ("💢 Rage", "illegal", "angry", "#9f1239"),
            ("⭐ Level Up", "level_up", "excited", "#b45309"),
        ):
            tk.Button(
                sb_bar, text=lbl, command=lambda k=skind, e=ekey: fire_sfx(k, e),
                bg=bgc, fg="#fff", relief="flat", padx=6, pady=4, font=("Segoe UI", 8, "bold"),
            ).pack(side="left", padx=2)

        # Screen Vision Launcher Card
        vision_card = tk.Frame(
            tab_play, bg="#201836", padx=14, pady=12,
            highlightthickness=1, highlightbackground=p.BORDER,
        )
        vision_card.pack(fill="both", expand=True)
        tk.Label(
            vision_card, text="SCREEN VISION COMPANION (PERMITTED PRACTICE / ANALYSIS BOARDS)",
            bg="#201836", fg="#c084fc", font=("Segoe UI", 9, "bold"), anchor="w",
        ).pack(fill="x", pady=(0, 8))

        grid = tk.Frame(vision_card, bg="#201836")
        grid.pack(fill="x")

        win_var = tk.StringVar(value=self.settings.window_title)
        mode_var = tk.StringVar(value=self.settings.operating_mode)
        style_var = tk.StringVar(value=self.settings.playing_style)
        orient_var = tk.StringVar(value=self.settings.orientation)
        seat_var = tk.StringVar(value=self.settings.play_as)
        profile_var = tk.StringVar(
            value=self.settings.samples_paths[0] if self.settings.samples_paths else ""
        )
        bootstrap_var = tk.BooleanVar(value=False)
        voice_var = tk.BooleanVar(value=self.settings.voice_enabled)
        mic_listen_var = tk.BooleanVar(value=self.settings.voice_listen)
        overlay_var = tk.BooleanVar(value=self.settings.obs_overlay_enabled)
        hide_prev_var = tk.BooleanVar(value=self.settings.hide_preview)

        tk.Label(grid, text="Target Window:", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w", pady=4)
        win_combo = ttk.Combobox(grid, textvariable=win_var, width=42)
        win_combo.grid(row=0, column=1, columnspan=2, sticky="ew", padx=6, pady=4)

        def refresh_windows() -> None:
            try:
                from .vision import list_visible_windows

                titles = [title for _hwnd, title in list_visible_windows()]
            except Exception:
                titles = []
            win_combo["values"] = titles
            if titles and not win_var.get():
                preferred = next(
                    (
                        t for t in titles
                        if any(k in t.lower() for k in ("practice", "chess", "brave", "chrome", "edge"))
                    ),
                    titles[0],
                )
                win_var.set(preferred)
            status_bar_var.set(f"Found {len(titles)} visible application window(s).")

        tk.Button(
            grid, text="Refresh", command=refresh_windows, bg="#312550", fg="#fff",
            relief="flat", padx=10, pady=3,
        ).grid(row=0, column=3, sticky="ew", pady=4)

        tk.Label(grid, text="Operating Mode:", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w", pady=4)
        ttk.Combobox(
            grid, textvariable=mode_var, state="readonly",
            values=("observe", "analysis", "assisted_play", "practice_automation", "stream"),
        ).grid(row=1, column=1, sticky="ew", padx=6, pady=4)

        tk.Label(grid, text="Playing Style:", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9)).grid(row=1, column=2, sticky="w", padx=(10, 0), pady=4)
        ttk.Combobox(
            grid, textvariable=style_var, state="readonly",
            values=tuple(s.value for s in PlayingStyle),
        ).grid(row=1, column=3, sticky="ew", padx=(6, 0), pady=4)

        tk.Label(grid, text="Orientation:", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w", pady=4)
        ttk.Combobox(
            grid, textvariable=orient_var, state="readonly", values=("white-bottom", "black-bottom"),
        ).grid(row=2, column=1, sticky="ew", padx=6, pady=4)

        tk.Label(grid, text="Rooki Plays As:", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9)).grid(row=2, column=2, sticky="w", padx=(10, 0), pady=4)
        ttk.Combobox(
            grid, textvariable=seat_var, state="readonly", values=("top", "bottom", "white", "black"),
        ).grid(row=2, column=3, sticky="ew", padx=(6, 0), pady=4)

        tk.Label(grid, text="Calibration File:", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9)).grid(row=3, column=0, sticky="w", pady=4)
        ttk.Combobox(
            grid, textvariable=profile_var,
            values=[str(p) for p in discover_sample_profiles()],
        ).grid(row=3, column=1, columnspan=2, sticky="ew", padx=6, pady=4)

        def browse_profile() -> None:
            chosen = filedialog.askopenfilename(
                title="Select Piece Calibration JSON",
                filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
            )
            if chosen:
                profile_var.set(chosen)

        tk.Button(
            grid, text="Browse", command=browse_profile, bg="#312550", fg="#fff",
            relief="flat", padx=10, pady=3,
        ).grid(row=3, column=3, sticky="ew", pady=4)
        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(3, weight=1)

        opts = tk.Frame(vision_card, bg="#201836")
        opts.pack(fill="x", pady=(6, 8))
        for idx, (text, var) in enumerate((
            ("Bootstrap Move-1 Board", bootstrap_var),
            ("Spoken Voice (TTS)", voice_var),
            ("Mic Commands (Vosk)", mic_listen_var),
            ("OBS Overlay Server", overlay_var),
            ("Compact HUD (Hide Large Preview)", hide_prev_var),
        )):
            tk.Checkbutton(
                opts, text=text, variable=var, bg="#201836", fg="#f5f3ff",
                selectcolor="#251c3d", activebackground="#201836", activeforeground="#ffffff",
                font=("Segoe UI", 9),
            ).grid(row=idx // 3, column=idx % 3, sticky="w", padx=(0, 12), pady=1)

        def launch_vision() -> None:
            self._save_current_settings()
            if overlay_var.get() or mode_var.get() == "stream":
                self._stop_preview_overlay()
                _refresh_obs_badges()
            target_win = win_var.get().strip()
            if not target_win:
                refresh_windows()
                target_win = win_var.get().strip()
            if not target_win:
                messagebox.showwarning(
                    "No Target Window Selected",
                    "Please open a browser or Rooki Vision Target Board, click 'Refresh', "
                    "and pick it in Target Window before launching Vision Companion.",
                )
                return
            args = [
                "--floating-controls",
                "--fps", str(self.settings.vision_fps),
                "--mode", mode_var.get(),
                "--style", style_var.get(),
                "--orientation", orient_var.get(),
                "--play-as", seat_var.get(),
                "--window-title", target_win,
            ]
            if hide_prev_var.get():
                args.append("--hide-preview")
            if bootstrap_var.get():
                args.append("--bootstrap-start")
            elif profile_var.get().strip():
                args.extend(["--samples", profile_var.get().strip()])
            if mode_var.get() == "practice_automation":
                args.append("--auto-play")
            if voice_var.get():
                args.append("--voice")
                if self.settings.tts_voice:
                    args.extend(["--tts-voice", self.settings.tts_voice])
                args.extend(["--tts-rate", str(self.settings.tts_rate)])
                args.extend(["--tts-volume", f"{self.settings.tts_volume:.2f}"])
                args.extend(["--tts-pitch", f"{self.settings.tts_pitch_semitones:.2f}"])
            if mic_listen_var.get():
                args.append("--voice-listen")
                if self.settings.vosk_model_path:
                    args.extend(["--voice-model", self.settings.vosk_model_path])
                if self.settings.mic_device:
                    args.extend(["--mic-device", self.settings.mic_device])
            if overlay_var.get():
                args.extend(["--overlay", "--overlay-port", str(self.settings.obs_overlay_port)])
            if self.settings.stockfish_path:
                args.extend(["--stockfish", self.settings.stockfish_path])
            if self.settings.chat_enabled and self.settings.chat_channel.strip():
                args.extend([
                    "--chat-platform", self.settings.chat_platform,
                    "--chat-channel", self.settings.chat_channel.strip(),
                    "--chat-reply-mode", self.settings.chat_reply_mode,
                ])
                if not self.settings.chat_post_replies:
                    args.append("--no-chat-post")
            self._spawn_module("rooki.vision", *args, on_failure=_report_spawn_failure)
            status_bar_var.set("Launching Rooki Live Screen Vision Companion… (log: logs/vision_last.log)")

        def view_vision_log() -> None:
            log_path = Path("logs/vision_last.log")
            if not log_path.is_file():
                messagebox.showinfo("Vision Log", "No vision launch log recorded yet.")
                return
            content = log_path.read_text(encoding="utf-8", errors="replace")[-3000:] or "(log is empty)"
            messagebox.showinfo("Last Vision Launch Log (logs/vision_last.log)", content)

        def auto_calibrate_from_image() -> None:
            img_path = filedialog.askopenfilename(
                title="Select Move-1 Chessboard Screenshot (White or Black at bottom)",
                initialdir=str(Path("data").resolve()) if Path("data").is_dir() else None,
                filetypes=[("PNG/JPG images", "*.png;*.jpg;*.jpeg"), ("All files", "*.*")],
            )
            if not img_path:
                return
            try:
                import cv2

                from .board_detection import detect_board_region
                from .board_geometry import BoardRegion, crop_squares
                from .piece_recognition import create_start_position_profile

                frame = cv2.imread(img_path)
                if frame is None:
                    raise ValueError(f"Could not read image: {img_path}")
                h, w = frame.shape[:2]
                det = detect_board_region(frame)
                if det is not None:
                    region = det.region
                elif 0.85 <= (w / max(1, h)) <= 1.15 and min(w, h) >= 240:
                    side = min(w, h)
                    region = BoardRegion((w - side) // 2, (h - side) // 2, side, side)
                else:
                    raise ValueError(
                        "Could not auto-detect an 8x8 chessboard grid in that image. "
                        "Use 'Manual Calibrator' to drag around the board."
                    )
                chosen_orient = orient_var.get()
                mapped = list(crop_squares(frame, region, chosen_orient))
                out_path = Path("data/piece_samples.json")
                rec = create_start_position_profile(mapped, out_path)
                rec.validate_complete()
                eval_res = rec.evaluate_self()
                profile_var.set(str(out_path))
                self._save_current_settings()
                status_bar_var.set(
                    f"Auto-calibrated {out_path} ({eval_res.accuracy:.0%} LOO accuracy, {region.width}x{region.height} grid)!"
                )
                messagebox.showinfo(
                    "Auto-Calibration Complete!",
                    f"Saved calibrated piece profile to:\n{out_path.resolve()}\n\n"
                    f"Detected board grid: {region.width}x{region.height} ({chosen_orient})\n"
                    f"Self-check accuracy: {eval_res.correct}/{eval_res.total} ({eval_res.accuracy:.1%})\n\n"
                    "Rooki is now ready to recognize this board theme automatically!",
                )
            except Exception as exc:
                messagebox.showerror("Auto-Calibration Failed", str(exc))

        def launch_calibrator() -> None:
            img = filedialog.askopenfilename(
                title="Select Saved Chessboard Screenshot (press S in vision to save one)",
                initialdir=str(Path("data").resolve()) if Path("data").is_dir() else None,
                filetypes=[("PNG/JPG images", "*.png;*.jpg;*.jpeg"), ("All files", "*.*")],
            )
            if img:
                self._spawn_module("rooki.calibrate", "--image", img, on_failure=_report_spawn_failure)
                status_bar_var.set("Opened Rooki Calibrator (auto-detecting 8x8 board)!")

        v_btns = tk.Frame(vision_card, bg="#201836")
        v_btns.pack(fill="x", pady=(4, 0))
        tk.Button(
            v_btns, text="👁  Launch Vision Companion", command=launch_vision,
            bg="#1d4ed8", fg="#ffffff", activebackground="#2563eb", relief="flat",
            font=("Segoe UI", 10, "bold"), padx=14, pady=9,
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            v_btns, text="📸  Auto-Calibrate Move-1 Pic", command=auto_calibrate_from_image,
            bg="#15803d", fg="#ffffff", activebackground="#16a34a", relief="flat",
            font=("Segoe UI", 9, "bold"), padx=10, pady=9,
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            v_btns, text="🎨  Manual Calibrator", command=launch_calibrator,
            bg="#312550", fg="#ffffff", relief="flat", font=("Segoe UI", 9, "bold"), padx=10, pady=9,
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            v_btns, text="📄  Vision Log", command=view_vision_log,
            bg="#251c3d", fg="#c4b5dc", relief="flat", font=("Segoe UI", 9), padx=10, pady=9,
        ).pack(side="left")

        # ── TAB 2: STREAM CHAT & PLATFORMS ────────────────────────────────────
        chat_plat_var = tk.StringVar(value=self.settings.chat_platform or "twitch")
        chat_channel_var = tk.StringVar(
            value=self.settings.chat_channel or os.environ.get("TWITCH_CHANNEL", "")
        )
        chat_kick_room_var = tk.StringVar(value=self.settings.chat_kick_room_id)
        chat_mode_var = tk.StringVar(value=self.settings.chat_reply_mode or "mentions_and_questions")
        chat_auto_var = tk.BooleanVar(value=self.settings.chat_enabled)
        chat_post_var = tk.BooleanVar(value=self.settings.chat_post_replies)
        chat_speak_var = tk.BooleanVar(value=self.settings.chat_speak_replies)
        chat_status_var = tk.StringVar(value="Chat status: Disconnected")

        # Secret inputs (masked; saved ONLY to .env, never settings.json!)
        twitch_cid_var = tk.StringVar(value=os.environ.get("TWITCH_CLIENT_ID", ""))
        twitch_tok_var = tk.StringVar(value=os.environ.get("TWITCH_ACCESS_TOKEN", ""))
        yt_key_var = tk.StringVar(value=os.environ.get("YOUTUBE_API_KEY", ""))
        yt_tok_var = tk.StringVar(value=os.environ.get("YOUTUBE_ACCESS_TOKEN", ""))
        kick_tok_var = tk.StringVar(value=os.environ.get("KICK_ACCESS_TOKEN", ""))

        # Optional LLM fields
        llm_enabled_var = tk.BooleanVar(
            value=self.settings.llm_enabled
            or os.environ.get("ROOKI_LLM_ENABLED", "false").casefold() in {"1", "true", "yes"}
        )
        llm_url_var = tk.StringVar(
            value=os.environ.get("ROOKI_LLM_BASE_URL", self.settings.llm_base_url)
        )
        llm_model_var = tk.StringVar(
            value=os.environ.get("ROOKI_LLM_MODEL", self.settings.llm_model)
        )
        llm_key_var = tk.StringVar(value=os.environ.get("ROOKI_LLM_API_KEY", ""))

        plat_card = tk.Frame(
            tab_chat, bg="#201836", padx=12, pady=10,
            highlightthickness=1, highlightbackground=p.BORDER,
        )
        plat_card.pack(fill="x", pady=(0, 8))

        hint_var = tk.StringVar()
        _HINTS = {
            "twitch": (
                "TWITCH EASY SETUP: Enter ONLY your channel name to connect immediately in zero-token read mode "
                "(Rooki reads every comment & answers aloud!). Optional: add Client ID + Token below to also post written replies in chat."
            ),
            "youtube": (
                "YOUTUBE LIVE SETUP: Paste your YouTube Live watch URL (or 11-char Video ID) + a YouTube Data API v3 Key "
                "to read comments & answer aloud. Optional: add an OAuth Token to also write replies in YouTube Live chat."
            ),
            "kick": (
                "KICK EASY SETUP: Enter ONLY your Kick channel name to read live comments with zero API keys! "
                "Optional: add Kick Access Token below to also post written replies."
            ),
        }

        tk.Label(
            plat_card, text="CONNECT TO LIVE COMMENT SECTIONS (TWITCH • YOUTUBE LIVE • KICK)",
            bg="#201836", fg="#6ee7b7", font=("Segoe UI", 9, "bold"), anchor="w",
        ).pack(fill="x")
        tk.Label(
            plat_card, textvariable=hint_var, bg="#201836", fg="#c4b5dc",
            font=("Segoe UI", 8), anchor="w", justify="left", wraplength=790,
        ).pack(fill="x", pady=(3, 8))

        pg = tk.Frame(plat_card, bg="#201836")
        pg.pack(fill="x")

        tk.Label(pg, text="Platform:", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", pady=3)
        plat_combo = ttk.Combobox(pg, textvariable=chat_plat_var, state="readonly", values=("twitch", "youtube", "kick"), width=14)
        plat_combo.grid(row=0, column=1, sticky="ew", padx=6, pady=3)

        chan_lbl = tk.Label(pg, text="Channel / Live URL:", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9, "bold"))
        chan_lbl.grid(row=0, column=2, sticky="w", padx=(8, 0), pady=3)
        tk.Entry(pg, textvariable=chat_channel_var, bg="#130e21", fg="#fff", insertbackground="#fff", relief="flat").grid(row=0, column=3, columnspan=2, sticky="ew", padx=6, pady=3)

        tk.Label(pg, text="When to Answer:", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w", pady=3)
        ttk.Combobox(
            pg, textvariable=chat_mode_var, state="readonly",
            values=("mentions_and_questions", "active_streamer", "commands_only"),
        ).grid(row=1, column=1, sticky="ew", padx=6, pady=3)

        cred1_lbl = tk.Label(pg, text="Client ID / API Key:", bg="#201836", fg="#c4b5dc", font=("Segoe UI", 8))
        cred1_lbl.grid(row=1, column=2, sticky="w", padx=(8, 0), pady=3)
        cred1_entry = tk.Entry(pg, show="•", bg="#130e21", fg="#fff", insertbackground="#fff", relief="flat")
        cred1_entry.grid(row=1, column=3, sticky="ew", padx=6, pady=3)

        cred2_lbl = tk.Label(pg, text="Optional Reply Token:", bg="#201836", fg="#c4b5dc", font=("Segoe UI", 8))
        cred2_lbl.grid(row=2, column=2, sticky="w", padx=(8, 0), pady=3)
        cred2_entry = tk.Entry(pg, show="•", bg="#130e21", fg="#fff", insertbackground="#fff", relief="flat")
        cred2_entry.grid(row=2, column=3, sticky="ew", padx=6, pady=3)

        def show_platform_guide() -> None:
            plat = chat_plat_var.get()
            if plat == "twitch":
                msg = (
                    "Twitch Setup Guide:\n\n"
                    "• EASIEST (0 keys): Type ONLY your Twitch channel name and click 'Connect Live Chat'. "
                    "Rooki reads chat live and speaks her replies on stream!\n\n"
                    "• FULL BOT REPLIES (optional):\n"
                    "  1. Visit dev.twitch.tv/console -> Register App (Client ID).\n"
                    "  2. Generate a User Access Token with scopes: user:read:chat and user:write:chat.\n"
                    "  3. Paste Client ID and Access Token here and click Save Platform Config.\n"
                    "  (Tokens are saved privately to .env, never committed to Git.)"
                )
            elif plat == "youtube":
                msg = (
                    "YouTube Live Setup Guide:\n\n"
                    "• READ + VOICE REPLIES:\n"
                    "  1. In Google Cloud Console, enable 'YouTube Data API v3' and create an API Key.\n"
                    "  2. Paste your YouTube Live watch URL (or 11-char Video ID) + API Key here.\n\n"
                    "• WRITTEN CHAT REPLIES (optional):\n"
                    "  Add a YouTube OAuth Access Token (scope: youtube.force-ssl) in the Reply Token field."
                )
            else:
                msg = (
                    "Kick Setup Guide:\n\n"
                    "• EASIEST (0 keys): Enter your Kick channel slug (e.g. mychannel) and click 'Connect Live Chat'!\n"
                    "  If Kick blocks automatic room lookup, enter your numeric Chatroom ID in the first optional box.\n\n"
                    "• WRITTEN CHAT REPLIES (optional): Add your Kick OAuth Access Token in the Reply Token field."
                )
            messagebox.showinfo(f"{plat.capitalize()} Setup Guide", msg)

        tk.Button(
            pg, text="? Setup Guide", command=show_platform_guide,
            bg="#312550", fg="#fff", relief="flat", padx=8, pady=3,
        ).grid(row=1, column=4, rowspan=2, sticky="nsew", padx=(2, 0), pady=3)

        # Bind cred entries dynamically to whichever platform is selected
        def sync_platform_fields(_event=None) -> None:
            plat = chat_plat_var.get()
            hint_var.set(_HINTS.get(plat, ""))
            if plat == "twitch":
                chan_lbl.configure(text="Twitch Channel:")
                cred1_lbl.configure(text="Twitch Client ID (opt):")
                cred1_entry.configure(textvariable=twitch_cid_var, show="•")
                cred2_lbl.configure(text="Twitch Token (opt):")
                cred2_entry.configure(textvariable=twitch_tok_var, show="•")
            elif plat == "youtube":
                chan_lbl.configure(text="YouTube Live URL / ID:")
                cred1_lbl.configure(text="YouTube API Key:")
                cred1_entry.configure(textvariable=yt_key_var, show="•")
                cred2_lbl.configure(text="YouTube OAuth (opt):")
                cred2_entry.configure(textvariable=yt_tok_var, show="•")
            else:
                chan_lbl.configure(text="Kick Channel Slug:")
                cred1_lbl.configure(text="Kick Room ID (opt):")
                cred1_entry.configure(textvariable=chat_kick_room_var, show="")
                cred2_lbl.configure(text="Kick Token (opt):")
                cred2_entry.configure(textvariable=kick_tok_var, show="•")

        plat_combo.bind("<<ComboboxSelected>>", sync_platform_fields)
        sync_platform_fields()

        pg.columnconfigure(1, weight=1)
        pg.columnconfigure(3, weight=1)

        chat_toggles = tk.Frame(plat_card, bg="#201836")
        chat_toggles.pack(fill="x", pady=(6, 4))
        for lbl, var in (
            ("Auto-connect in Practice / Vision", chat_auto_var),
            ("Speak answers aloud (TTS)", chat_speak_var),
            ("Post written replies in chat (if token set)", chat_post_var),
            ("Enable optional Ollama / LLM chat brain", llm_enabled_var),
        ):
            tk.Checkbutton(
                chat_toggles, text=lbl, variable=var, bg="#201836", fg="#f5f3ff",
                selectcolor="#251c3d", activebackground="#201836", activeforeground="#fff",
                font=("Segoe UI", 8),
            ).pack(side="left", padx=(0, 8))

        # Compact optional LLM bar
        llm_row = tk.Frame(plat_card, bg="#201836")
        llm_row.pack(fill="x", pady=(2, 6))
        tk.Label(llm_row, text="LLM URL:", bg="#201836", fg="#9281b5", font=("Segoe UI", 8)).pack(side="left")
        tk.Entry(llm_row, textvariable=llm_url_var, width=26, bg="#130e21", fg="#fff", relief="flat").pack(side="left", padx=(4, 8))
        tk.Label(llm_row, text="Model:", bg="#201836", fg="#9281b5", font=("Segoe UI", 8)).pack(side="left")
        tk.Entry(llm_row, textvariable=llm_model_var, width=14, bg="#130e21", fg="#fff", relief="flat").pack(side="left", padx=(4, 8))
        tk.Label(llm_row, text="API Key (opt):", bg="#201836", fg="#9281b5", font=("Segoe UI", 8)).pack(side="left")
        tk.Entry(llm_row, textvariable=llm_key_var, show="•", width=16, bg="#130e21", fg="#fff", relief="flat").pack(side="left", padx=4)

        # Live Chat Feed & Simulator Card
        feed_card = tk.Frame(
            tab_chat, bg="#201836", padx=12, pady=10,
            highlightthickness=1, highlightbackground=p.BORDER,
        )
        feed_card.pack(fill="both", expand=True)

        feed_top = tk.Frame(feed_card, bg="#201836")
        feed_top.pack(fill="x", pady=(0, 6))
        tk.Label(
            feed_top, textvariable=chat_status_var, bg="#201836", fg="#c084fc",
            font=("Segoe UI", 9, "bold"), anchor="w",
        ).pack(side="left")

        chat_log = tk.Text(
            feed_card, height=11, bg="#130e21", fg="#f5f3ff",
            font=("Consolas", 9), relief="flat", padx=8, pady=6, state="disabled",
        )
        chat_log.pack(fill="both", expand=True, pady=(0, 8))

        def append_chat_log(line: str) -> None:
            def _do() -> None:
                chat_log.configure(state="normal")
                chat_log.insert("end", line + "\n")
                chat_log.see("end")
                chat_log.configure(state="disabled")

            root.after(0, _do)

        def build_preview_responder() -> StreamChatResponder:
            llm_client = OptionalLLMClient(
                enabled=llm_enabled_var.get(),
                base_url=llm_url_var.get().strip(),
                api_key=llm_key_var.get().strip(),
                model=llm_model_var.get().strip(),
            )
            return StreamChatResponder(
                personality=self.personality,
                reply_mode=chat_mode_var.get(),
                get_context=lambda: LiveGameContext(
                    status_text="live in Rooki Control Center",
                    engine_name="Stockfish" if self.settings.stockfish_path else "Local Strategy",
                ),
                llm_client=llm_client,
                memory=self.memory,
                viewer_memory_enabled=self.settings.viewer_memory_enabled,
                highlights=self.highlights,
                profile_manager=self._profile_manager,
            )

        live_responder_holder = {"responder": build_preview_responder()}

        def handle_incoming_comment(msg: ChatMessage) -> str | None:
            responder = live_responder_holder["responder"]
            responder.reply_mode = chat_mode_var.get()
            decision = responder.handle_message(msg)
            badge = "[MOD] " if msg.is_moderator else ""
            append_chat_log(f"[{msg.platform.upper()}] {badge}{msg.author}: {msg.text}")
            if decision.should_reply:
                append_chat_log(f"  ↳ ROOKI ({decision.reason}): {decision.reply_text}")
                if chat_speak_var.get() and decision.speak_text:
                    try:
                        if self._preview_speech is None:
                            self._preview_speech = SpeechOutput(
                                rate=self.settings.tts_rate,
                                volume=self.settings.tts_volume,
                                voice=self.settings.tts_voice or None,
                                pitch_semitones=self.settings.tts_pitch_semitones,
                            )
                        self._preview_speech.speak(decision.speak_text, self.personality.mood)
                    except Exception:
                        pass
                return decision.reply_text if chat_post_var.get() else None
            append_chat_log(f"  ↳ (skipped: {decision.reason})")
            return None

        def save_platform_config() -> None:
            self._save_current_settings()
            env_updates: dict[str, str] = {
                "TWITCH_CHANNEL": chat_channel_var.get().strip() if chat_plat_var.get() == "twitch" else os.environ.get("TWITCH_CHANNEL", ""),
                "ROOKI_LLM_ENABLED": "true" if llm_enabled_var.get() else "false",
                "ROOKI_LLM_BASE_URL": llm_url_var.get().strip(),
                "ROOKI_LLM_MODEL": llm_model_var.get().strip(),
            }
            if twitch_cid_var.get().strip():
                env_updates["TWITCH_CLIENT_ID"] = twitch_cid_var.get().strip()
                os.environ["TWITCH_CLIENT_ID"] = twitch_cid_var.get().strip()
            if twitch_tok_var.get().strip():
                env_updates["TWITCH_ACCESS_TOKEN"] = twitch_tok_var.get().strip()
                os.environ["TWITCH_ACCESS_TOKEN"] = twitch_tok_var.get().strip()
            if yt_key_var.get().strip():
                env_updates["YOUTUBE_API_KEY"] = yt_key_var.get().strip()
                os.environ["YOUTUBE_API_KEY"] = yt_key_var.get().strip()
            if yt_tok_var.get().strip():
                env_updates["YOUTUBE_ACCESS_TOKEN"] = yt_tok_var.get().strip()
                os.environ["YOUTUBE_ACCESS_TOKEN"] = yt_tok_var.get().strip()
            if kick_tok_var.get().strip():
                env_updates["KICK_ACCESS_TOKEN"] = kick_tok_var.get().strip()
                os.environ["KICK_ACCESS_TOKEN"] = kick_tok_var.get().strip()
            if llm_key_var.get().strip():
                env_updates["ROOKI_LLM_API_KEY"] = llm_key_var.get().strip()
                os.environ["ROOKI_LLM_API_KEY"] = llm_key_var.get().strip()
            os.environ["ROOKI_LLM_ENABLED"] = env_updates["ROOKI_LLM_ENABLED"]
            os.environ["ROOKI_LLM_BASE_URL"] = env_updates["ROOKI_LLM_BASE_URL"]
            os.environ["ROOKI_LLM_MODEL"] = env_updates["ROOKI_LLM_MODEL"]
            write_env_updates(env_updates)
            live_responder_holder["responder"] = build_preview_responder()
            status_bar_var.set("Saved platform settings (tokens stored privately in .env)!")

        def connect_live_chat() -> None:
            save_platform_config()
            if self._chat_manager is not None:
                self._chat_manager.stop()
            self._chat_manager = StreamChatManager(
                on_chat=handle_incoming_comment,
                on_status=lambda st: root.after(0, lambda s=st: chat_status_var.set(f"Chat status: {s}")),
            )
            plat = chat_plat_var.get()
            ch = chat_channel_var.get().strip()
            try:
                if plat == "twitch":
                    self._chat_manager.start_twitch(
                        ch,
                        client_id=twitch_cid_var.get().strip(),
                        access_token=twitch_tok_var.get().strip(),
                        allow_chat_replies=chat_post_var.get(),
                    )
                elif plat == "youtube":
                    self._chat_manager.start_youtube(
                        ch,
                        api_key=yt_key_var.get().strip(),
                        access_token=yt_tok_var.get().strip(),
                        allow_chat_replies=chat_post_var.get(),
                    )
                else:
                    self._chat_manager.start_kick(
                        ch,
                        chatroom_id=chat_kick_room_var.get().strip(),
                        access_token=kick_tok_var.get().strip(),
                        allow_chat_replies=chat_post_var.get(),
                    )
            except Exception as exc:
                messagebox.showerror("Chat Connection Error", str(exc))

        def disconnect_live_chat() -> None:
            if self._chat_manager is not None:
                self._chat_manager.stop()
            chat_status_var.set("Chat status: Disconnected")

        tk.Button(
            feed_top, text="Disconnect", command=disconnect_live_chat,
            bg="#251c3d", fg="#fff", relief="flat", padx=10, pady=4, font=("Segoe UI", 8, "bold"),
        ).pack(side="right", padx=(4, 0))
        tk.Button(
            feed_top, text="🔌 Connect Live Chat", command=connect_live_chat,
            bg="#15803d", fg="#fff", relief="flat", padx=10, pady=4, font=("Segoe UI", 8, "bold"),
        ).pack(side="right", padx=4)
        tk.Button(
            feed_top, text="💾 Save Platform Config", command=save_platform_config,
            bg="#1d4ed8", fg="#fff", relief="flat", padx=10, pady=4, font=("Segoe UI", 8, "bold"),
        ).pack(side="right", padx=4)

        # Built-in Offline Comment Simulator row
        sim_row = tk.Frame(feed_card, bg="#201836")
        sim_row.pack(fill="x")
        sim_user_var = tk.StringVar(value="ChessFan99")
        sim_msg_var = tk.StringVar(value="Hey Rooki, how do you play chess?")
        sim_mod_var = tk.BooleanVar(value=False)

        tk.Label(sim_row, text="Test Simulator:", bg="#201836", fg="#c084fc", font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Entry(sim_row, textvariable=sim_user_var, width=13, bg="#130e21", fg="#fff", relief="flat").pack(side="left", padx=4)
        sim_entry = tk.Entry(sim_row, textvariable=sim_msg_var, bg="#130e21", fg="#fff", insertbackground="#fff", relief="flat")
        sim_entry.pack(side="left", fill="x", expand=True, padx=4)
        tk.Checkbutton(
            sim_row, text="Mod", variable=sim_mod_var, bg="#201836", fg="#c4b5dc",
            selectcolor="#251c3d", activebackground="#201836", font=("Segoe UI", 8),
        ).pack(side="left", padx=2)

        def send_sim_comment(_event=None) -> None:
            txt = sim_msg_var.get().strip()
            if not txt:
                return
            msg = ChatMessage(
                platform="simulator",
                channel="local-test",
                author=sim_user_var.get().strip() or "Viewer",
                author_id=sim_user_var.get().strip().casefold() or "viewer",
                text=txt,
                is_moderator=sim_mod_var.get(),
            )
            handle_incoming_comment(msg)
            sim_msg_var.set("")

        sim_entry.bind("<Return>", send_sim_comment)
        tk.Button(
            sim_row, text="Send Test", command=send_sim_comment,
            bg="#7c3aed", fg="#fff", relief="flat", padx=10, pady=4, font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(4, 0))

        # ── TAB 3: SETUP & DEVICES ────────────────────────────────────────────
        sf_var = tk.StringVar(value=self.settings.stockfish_path)
        vosk_var = tk.StringVar(value=self.settings.vosk_model_path)
        tts_voice_var = tk.StringVar(value=self.settings.tts_voice or "en-US-AnaNeural")
        tts_rate_var = tk.IntVar(value=self.settings.tts_rate)
        tts_vol_var = tk.DoubleVar(value=self.settings.tts_volume)
        tts_pitch_var = tk.DoubleVar(value=self.settings.tts_pitch_semitones)
        mic_var = tk.StringVar(value=self.settings.mic_device)
        port_var = tk.IntVar(value=self.settings.obs_overlay_port)
        neural_status_var = tk.StringVar(
            value=(
                "Neural Anime Girl Voices (edge-tts): INSTALLED (en-US-AnaNeural / en-GB-MaisieNeural ready!)"
                if edge_tts_available()
                else "Offline Cute Pitch-Tuned Girl Voice active (+2.8st) • Click 'Install Neural Voice' for ultra-cute AnaNeural!"
            )
        )

        setup_grid = tk.Frame(
            tab_setup, bg="#201836", padx=14, pady=14,
            highlightthickness=1, highlightbackground=p.BORDER,
        )
        setup_grid.pack(fill="both", expand=True)

        def browse_sf() -> None:
            path = filedialog.askopenfilename(
                title="Locate Stockfish Executable",
                filetypes=[("Executables", "*.exe"), ("All files", "*.*")],
            )
            if path:
                sf_var.set(path)

        def auto_sf() -> None:
            found = discover_stockfish()
            if found:
                sf_var.set(str(found))
                status_bar_var.set(f"Found Stockfish: {found}")
            else:
                messagebox.showinfo(
                    "Stockfish Not Found",
                    "Could not auto-detect Stockfish.\nDownload Stockfish from stockfishchess.org, "
                    "extract it into ./stockfish/ or browse to the .exe.",
                )

        def test_sf() -> None:
            try:
                with StockfishEngine(sf_var.get() or None) as eng:
                    messagebox.showinfo("Stockfish Ready", f"UCI Handshake PASSED!\nEngine: {eng.engine_name}")
            except Exception as exc:
                messagebox.showerror("Stockfish Test Failed", str(exc))

        def browse_vosk() -> None:
            folder = filedialog.askdirectory(title="Select Extracted Vosk Model Folder")
            if folder:
                vosk_var.set(folder)

        def auto_vosk() -> None:
            found = discover_vosk_model()
            if found:
                vosk_var.set(str(found))
                status_bar_var.set(f"Found Vosk model: {found}")
            else:
                messagebox.showinfo("Vosk Not Found", "Extract vosk-model-small-en-us-0.15 into data/ and try again.")

        def test_voice() -> None:
            try:
                out = SpeechOutput(
                    rate=tts_rate_var.get(),
                    volume=tts_vol_var.get(),
                    voice=(
                        None
                        if tts_voice_var.get().strip() == "(Auto Cute Girl)"
                        else tts_voice_var.get().strip() or None
                    ),
                    pitch_semitones=tts_pitch_var.get(),
                )
                out.speak("Hey chat! It's Rooki! Ready to crush some chess tactics together?", "excited")
                threading.Timer(6.0, out.close).start()
                status_bar_var.set(f"Testing girl voice: {out.voice_name}")
            except Exception as exc:
                messagebox.showerror("Voice Test Failed", str(exc))

        def install_neural_voice() -> None:
            if edge_tts_available():
                messagebox.showinfo(
                    "Neural Voice Already Installed",
                    "edge-tts is already installed! Pick 'en-US-AnaNeural' or 'en-GB-MaisieNeural' "
                    "and click 'Test Voice' to hear Rooki's neural anime girl voice!",
                )
                return
            neural_status_var.set("Installing edge-tts Neural Girl Voice… please wait (~10s)")
            status_bar_var.set("Installing edge-tts in background…")

            def _do_install() -> None:
                try:
                    proc = subprocess.run(
                        [sys.executable, "-m", "pip", "install", "edge-tts"],
                        capture_output=True,
                        text=True,
                        timeout=120,
                    )
                    ok = proc.returncode == 0
                    detail = proc.stdout[-400:] if ok else (proc.stderr[-500:] or proc.stdout[-500:])
                except Exception as exc:
                    ok = False
                    detail = str(exc)

                def _finish() -> None:
                    if ok:
                        neural_status_var.set("Neural Anime Girl Voices (edge-tts): INSTALLED! Click Test Voice!")
                        status_bar_var.set("Installed edge-tts Neural Girl Voice! Ready to test.")
                        messagebox.showinfo(
                            "Neural Girl Voice Installed!",
                            "Installed Microsoft Neural Anime Girl Voices (edge-tts)!\n"
                            "Select 'en-US-AnaNeural' or 'en-GB-MaisieNeural' and click 'Test Voice'!",
                        )
                    else:
                        neural_status_var.set("Could not install edge-tts (offline?) — Pitch-Tuned Girl Voice still works!")
                        messagebox.showerror("Install Failed", f"Could not install edge-tts:\n\n{detail}")

                root.after(0, _finish)

            threading.Thread(target=_do_install, name="rooki-install-edge-tts", daemon=True).start()

        tk.Label(setup_grid, text="Stockfish Engine (.exe):", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", pady=6)
        tk.Entry(setup_grid, textvariable=sf_var, bg="#130e21", fg="#fff", insertbackground="#fff", relief="flat").grid(row=0, column=1, sticky="ew", padx=6, pady=6)
        sf_btns = tk.Frame(setup_grid, bg="#201836")
        sf_btns.grid(row=0, column=2, sticky="e")
        tk.Button(sf_btns, text="Auto", command=auto_sf, bg="#312550", fg="#fff", relief="flat", padx=8).pack(side="left", padx=2)
        tk.Button(sf_btns, text="Browse", command=browse_sf, bg="#312550", fg="#fff", relief="flat", padx=8).pack(side="left", padx=2)
        tk.Button(sf_btns, text="Test", command=test_sf, bg="#15803d", fg="#fff", relief="flat", padx=8).pack(side="left", padx=2)

        tk.Label(setup_grid, text="Vosk Speech Model:", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9, "bold")).grid(row=1, column=0, sticky="w", pady=6)
        tk.Entry(setup_grid, textvariable=vosk_var, bg="#130e21", fg="#fff", insertbackground="#fff", relief="flat").grid(row=1, column=1, sticky="ew", padx=6, pady=6)
        vsk_btns = tk.Frame(setup_grid, bg="#201836")
        vsk_btns.grid(row=1, column=2, sticky="e")
        tk.Button(vsk_btns, text="Auto", command=auto_vosk, bg="#312550", fg="#fff", relief="flat", padx=8).pack(side="left", padx=2)
        tk.Button(vsk_btns, text="Browse", command=browse_vosk, bg="#312550", fg="#fff", relief="flat", padx=8).pack(side="left", padx=2)

        mics = [f"{idx}: {name}" for idx, name in list_microphones()]
        tk.Label(setup_grid, text="Microphone Device:", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9, "bold")).grid(row=2, column=0, sticky="w", pady=6)
        ttk.Combobox(setup_grid, textvariable=mic_var, values=["(System Default)", *mics]).grid(row=2, column=1, columnspan=2, sticky="ew", padx=6, pady=6)

        voices = list_tts_voices()
        tk.Label(setup_grid, text="Expressive Human Voice:", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9, "bold")).grid(row=3, column=0, sticky="w", pady=6)
        ttk.Combobox(setup_grid, textvariable=tts_voice_var, values=["(Auto Natural Woman)", *voices]).grid(row=3, column=1, sticky="ew", padx=6, pady=6)
        v_btns_row = tk.Frame(setup_grid, bg="#201836")
        v_btns_row.grid(row=3, column=2, sticky="e")
        tk.Button(v_btns_row, text="Test Voice", command=test_voice, bg="#15803d", fg="#fff", relief="flat", padx=10).pack(side="left", padx=2)
        tk.Button(v_btns_row, text="⬇ Neural Voice", command=install_neural_voice, bg="#7c3aed", fg="#fff", relief="flat", padx=8).pack(side="left", padx=2)

        tk.Label(
            setup_grid, textvariable=neural_status_var, bg="#201836", fg="#c084fc",
            font=("Segoe UI", 8), anchor="w", justify="left",
        ).grid(row=4, column=1, columnspan=2, sticky="w", padx=6, pady=(0, 4))

        tk.Label(setup_grid, text="Voice Pitch Offset (0=Natural):", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9)).grid(row=5, column=0, sticky="w", pady=4)
        tk.Scale(setup_grid, from_=-3.0, to=3.0, resolution=0.2, orient="horizontal", variable=tts_pitch_var, bg="#201836", fg="#fff", highlightthickness=0).grid(row=5, column=1, columnspan=2, sticky="ew", padx=6)

        tk.Label(setup_grid, text="Speech Rate (WPM):", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9)).grid(row=6, column=0, sticky="w", pady=4)
        tk.Scale(setup_grid, from_=130, to=240, orient="horizontal", variable=tts_rate_var, bg="#201836", fg="#fff", highlightthickness=0).grid(row=6, column=1, columnspan=2, sticky="ew", padx=6)

        tk.Label(setup_grid, text="Speech Volume:", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9)).grid(row=7, column=0, sticky="w", pady=4)
        tk.Scale(setup_grid, from_=0.1, to=1.0, resolution=0.05, orient="horizontal", variable=tts_vol_var, bg="#201836", fg="#fff", highlightthickness=0).grid(row=7, column=1, columnspan=2, sticky="ew", padx=6)

        tk.Label(setup_grid, text="OBS Overlay Port:", bg="#201836", fg="#f5f3ff", font=("Segoe UI", 9)).grid(row=8, column=0, sticky="w", pady=4)
        tk.Entry(setup_grid, textvariable=port_var, width=10, bg="#130e21", fg="#fff", relief="flat").grid(row=8, column=1, sticky="w", padx=6, pady=4)
        setup_grid.columnconfigure(1, weight=1)

        def _sync_fields_to_settings() -> None:
            self.settings.window_title = win_var.get().strip()
            self.settings.operating_mode = mode_var.get()
            self.settings.playing_style = style_var.get()
            self.settings.difficulty = diff_var.get()
            self.settings.time_control = clock_var.get()
            self.settings.practice_board_theme = board_theme_var.get()
            self.settings.commentary_style = comm_style_var.get()
            self.personality.set_commentary_style(self.settings.commentary_style)
            self.settings.sfx_enabled = sfx_var.get()
            self.settings.obs_theme = obs_theme_var.get()
            self.settings.orientation = orient_var.get()
            self.settings.play_as = seat_var.get()
            self.settings.samples_paths = [profile_var.get().strip()] if profile_var.get().strip() else []
            has_c = bool(self.settings.samples_paths and Path(self.settings.samples_paths[0]).is_file())
            cal_pill_var.set("✓ Board Calibrated" if has_c else "○ Not Calibrated")
            cal_pill.configure(bg=("#15803d" if has_c else "#312550"))
            self.settings.voice_enabled = voice_var.get()
            self.settings.voice_listen = mic_listen_var.get()
            self.settings.obs_overlay_enabled = overlay_var.get()
            self.settings.hide_preview = hide_prev_var.get()
            self.settings.stockfish_path = sf_var.get().strip()
            self.settings.vosk_model_path = vosk_var.get().strip()
            tv = tts_voice_var.get().strip()
            self.settings.tts_voice = "" if tv in {"(Auto Feminine)", "(Auto Cute Girl)", "(Auto Natural Woman)"} else tv
            self.settings.tts_rate = int(tts_rate_var.get())
            self.settings.tts_volume = float(tts_vol_var.get())
            self.settings.tts_pitch_semitones = float(tts_pitch_var.get())
            mv = mic_var.get().strip()
            self.settings.mic_device = "" if mv == "(System Default)" else mv
            try:
                self.settings.obs_overlay_port = int(port_var.get())
            except ValueError:
                self.settings.obs_overlay_port = 8765
            refresh_obs_urls()
            # Chat non-secret settings
            self.settings.chat_enabled = chat_auto_var.get()
            self.settings.chat_platform = chat_plat_var.get()
            self.settings.chat_channel = chat_channel_var.get().strip()
            self.settings.chat_kick_room_id = chat_kick_room_var.get().strip()
            self.settings.chat_reply_mode = chat_mode_var.get()
            self.settings.chat_post_replies = chat_post_var.get()
            self.settings.chat_speak_replies = chat_speak_var.get()
            self.settings.llm_enabled = llm_enabled_var.get()
            self.settings.llm_base_url = llm_url_var.get().strip()
            self.settings.llm_model = llm_model_var.get().strip()
            self.settings.save()

        self._save_current_settings = _sync_fields_to_settings  # type: ignore[method-assign]

        def save_all_settings() -> None:
            self._save_current_settings()
            updates: dict[str, str] = {}
            if self.settings.stockfish_path:
                updates["STOCKFISH_PATH"] = self.settings.stockfish_path
            if self.settings.vosk_model_path:
                updates["ROOKI_VOSK_MODEL"] = self.settings.vosk_model_path
            updates["ROOKI_TTS_RATE"] = str(self.settings.tts_rate)
            updates["ROOKI_TTS_VOLUME"] = f"{self.settings.tts_volume:.2f}"
            updates["ROOKI_TTS_PITCH"] = f"{self.settings.tts_pitch_semitones:.2f}"
            if self.settings.tts_voice:
                updates["ROOKI_TTS_VOICE"] = self.settings.tts_voice
            write_env_updates(updates)
            status_bar_var.set("Saved settings to data/settings.json and updated .env!")

        tk.Button(
            setup_grid, text="💾  Save All Settings", command=save_all_settings,
            bg="#15803d", fg="#ffffff", font=("Segoe UI", 10, "bold"), relief="flat", padx=18, pady=8,
        ).grid(row=9, column=0, columnspan=3, sticky="w", pady=(10, 0))

        # ── TAB 4: HEALTH & MEMORY ────────────────────────────────────────────
        health_text = tk.Text(
            tab_health, height=16, bg="#130e21", fg="#f5f3ff",
            font=("Consolas", 9), relief="flat", padx=10, pady=8,
        )
        health_text.pack(fill="both", expand=True, pady=(0, 10))

        def refresh_health() -> None:
            checks = run_checks(
                voice_model=self.settings.vosk_model_path or None,
                stockfish_path=self.settings.stockfish_path or None,
            )
            stats = self.memory.stats()
            prog = self.memory.progression_summary()
            lines = ["=== SYSTEM PREFLIGHT ==="]
            for c in checks:
                lines.append(f"[{c.status:8}] {c.name}: {c.detail}")
            lines.append("")
            lines.append("=== TRAINING ARC & ACHIEVEMENTS ===")
            lines.append(
                f"Level {prog['level']} ({prog['xp_in_level']}/{prog['xp_for_next']} XP, total {prog['xp']} XP)  |  "
                f"Wins: {prog['wins']}  |  Win Streak: {prog['win_streak']} (Best: {prog['best_streak']})  |  "
                f"Puzzles Solved: {prog['puzzles_solved']}"
            )
            if prog["achievements"]:
                lines.append("Unlocked Badges: " + "  •  ".join(a["title"] for a in prog["achievements"]))
            else:
                lines.append("Unlocked Badges: (Play a match or solve a puzzle to unlock your first badge!)")
            lines.append("")
            lines.append("=== LOCAL MEMORY NOTEBOOK ===")
            lines.append(
                f"Archived games: {stats['games']} | Plies: {stats['plies']} | Lessons: {stats['lessons']}"
            )
            lines.append(self.memory.training_focus())
            viewers = self.memory.list_viewer_profiles(limit=200)
            lines.append(
                f"Viewer Memory: {len(viewers)} local profile(s) | "
                f"Persona: {self._profile_manager.active_profile.display_name} | "
                f"Stream Director Quiet Mode: {'ON' if self.settings.stream_director_quiet_mode else 'OFF'}"
            )
            health_text.configure(state="normal")
            health_text.delete("1.0", "end")
            health_text.insert("1.0", "\n".join(lines))
            health_text.configure(state="disabled")

        def run_smoke_ui() -> None:
            try:
                res = run_smoke()
                msg = "\n".join(f"{k}: {v}" for k, v in res.items())
                messagebox.showinfo("Offline Smoke Test PASSED", msg)
            except Exception as exc:
                messagebox.showerror("Smoke Test Failed", str(exc))

        def inspect_viewers_ui() -> None:
            win = tk.Toplevel(root)
            win.title("Local Viewer Profiles (Privacy Inspector)")
            win.geometry("620x360")
            win.configure(bg=p.BG_PANEL)
            apply_rooki_window_icon(win, tk)
            tk.Label(
                win,
                text="Local SQLite Viewer Profiles — select any profile to delete it permanently.",
                bg="#161124", fg="#c4b5dc", font=("Segoe UI", 9),
            ).pack(fill="x", padx=12, pady=(10, 6))
            lb = tk.Listbox(win, bg="#130e21", fg="#f5f3ff", font=("Consolas", 9), relief="flat")
            lb.pack(fill="both", expand=True, padx=12, pady=4)
            rows_ref: list[dict] = []

            def _reload() -> None:
                lb.delete(0, "end")
                rows_ref.clear()
                for vp in self.memory.list_viewer_profiles(limit=100):
                    rows_ref.append(vp)
                    flag = " [OPTED OUT]" if vp.get("opted_out") else ""
                    op = f" | opening={vp['favorite_opening']}" if vp.get("favorite_opening") else ""
                    lb.insert("end", f"{vp['viewer_id']} ({vp.get('display_name')}) seen={vp.get('times_seen')}{op}{flag}")

            def _delete_selected() -> None:
                sel = lb.curselection()
                if not sel:
                    return
                vp = rows_ref[sel[0]]
                if messagebox.askyesno("Delete Viewer Profile", f"Delete {vp['viewer_id']} and all associated history?"):
                    self.memory.delete_viewer_by_id(vp["viewer_id"])
                    _reload()
                    refresh_health()

            bar = tk.Frame(win, bg="#161124")
            bar.pack(fill="x", padx=12, pady=8)
            tk.Button(bar, text="🗑 Delete Selected Viewer", command=_delete_selected, bg="#9f1239", fg="#fff", relief="flat", padx=10, pady=5).pack(side="left")
            tk.Button(bar, text="Close", command=win.destroy, bg="#312550", fg="#fff", relief="flat", padx=10, pady=5).pack(side="right")
            _reload()

        def toggle_quiet_mode() -> None:
            self.settings.stream_director_quiet_mode = not self.settings.stream_director_quiet_mode
            self.settings.save()
            quiet_btn.configure(
                text=("🔇 Quiet Mode: ON" if self.settings.stream_director_quiet_mode else "🔊 Quiet Mode: OFF"),
                bg=("#b45309" if self.settings.stream_director_quiet_mode else "#312550"),
            )
            refresh_health()
            status_bar_var.set(
                f"Stream Director Quiet Mode {'enabled' if self.settings.stream_director_quiet_mode else 'disabled'}."
            )

        def export_memory() -> None:
            out = filedialog.asksaveasfilename(
                title="Export Rooki Memory",
                defaultextension=".json",
                initialfile="rooki_memory_export.json",
                filetypes=[("JSON", "*.json")],
            )
            if out:
                self.memory.export_snapshot(out)
                status_bar_var.set(f"Exported local memory to {out}")

        def clear_memory() -> None:
            if messagebox.askyesno(
                "Clear Local Memory",
                "Delete all saved games, lessons, preferences, and memories from data/rooki_memory.sqlite3?",
            ):
                self.memory.clear_all()
                refresh_health()
                status_bar_var.set("Cleared local memory database.")

        h_btns = tk.Frame(tab_health, bg="#161124")
        h_btns.pack(fill="x")
        tk.Button(h_btns, text="🔄 Refresh Checks", command=refresh_health, bg="#312550", fg="#fff", relief="flat", padx=10, pady=7).pack(side="left", padx=(0, 6))
        tk.Button(h_btns, text="🧪 Run Smoke Test", command=run_smoke_ui, bg="#1d4ed8", fg="#fff", relief="flat", padx=10, pady=7).pack(side="left", padx=(0, 6))
        tk.Button(h_btns, text="👥 Viewer Profiles", command=inspect_viewers_ui, bg="#7c3aed", fg="#fff", relief="flat", padx=10, pady=7).pack(side="left", padx=(0, 6))
        quiet_btn = tk.Button(
            h_btns,
            text=("🔇 Quiet Mode: ON" if self.settings.stream_director_quiet_mode else "🔊 Quiet Mode: OFF"),
            command=toggle_quiet_mode,
            bg=("#b45309" if self.settings.stream_director_quiet_mode else "#312550"),
            fg="#fff", relief="flat", padx=10, pady=7,
        )
        quiet_btn.pack(side="left", padx=(0, 6))
        tk.Button(h_btns, text="📤 Export JSON", command=export_memory, bg="#15803d", fg="#fff", relief="flat", padx=10, pady=7).pack(side="left", padx=(0, 6))
        tk.Button(h_btns, text="🗑 Clear Memory", command=clear_memory, bg="#9f1239", fg="#fff", relief="flat", padx=10, pady=7).pack(side="right")

        # Footer status bar
        tk.Label(
            root, textvariable=status_bar_var, bg="#0b0814", fg="#9281b5",
            font=("Segoe UI", 9), anchor="w", padx=14, pady=6,
        ).pack(fill="x", side="bottom")

        def on_close() -> None:
            self._stop_preview_overlay()
            if self._chat_manager is not None:
                self._chat_manager.stop()
            if self._studio_speech is not None:
                self._studio_speech.close()
            if self._preview_speech is not None:
                self._preview_speech.close()
            studio_sprites.clear()
            root.destroy()

        def _attach_rooki_hovers(widget) -> None:
            hover_map = {
                p.VIOLET: p.VIOLET_HOVER,
                p.EMERALD: p.EMERALD_HOVER,
                p.GOLD_BTN: p.GOLD_HOVER,
                p.SKY_BTN: p.SKY_HOVER,
                p.EVIL: p.EVIL_HOVER,
                p.DANGER: p.DANGER_HOVER,
                p.SEC_BTN: p.SEC_HOVER,
                p.GHOST_BTN: p.GHOST_HOVER,
                "#be185d": "#db2777",
            }
            for child in widget.winfo_children():
                if isinstance(child, tk.Button) and child is not evil_toggle_btn and child not in preset_buttons.values():
                    cur_bg = str(child.cget("bg")).lower()
                    if cur_bg in hover_map:
                        bind_button_hover(child, cur_bg, hover_map[cur_bg])
                _attach_rooki_hovers(child)

        root.protocol("WM_DELETE_WINDOW", on_close)
        _attach_rooki_hovers(root)
        refresh_windows()
        refresh_health()
        root.mainloop()

    def _save_current_settings(self) -> None:
        self.settings.save()


def main() -> None:
    RookiControlCenter().run()


if __name__ == "__main__":
    main()
