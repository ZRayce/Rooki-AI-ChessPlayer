"""Continuous, occlusion-independent capture of a selected Windows application window.

Rooki captures the selected window with Windows Graphics Capture (WGC), verifies
an 8x8 board grid, recognizes pieces with background-invariant cues, validates
positions through python-chess + temporal tracking, plans moves with Stockfish
or local strategy, and enforces ActionGuard + EmergencyStop before every action.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from pathlib import Path
from queue import SimpleQueue
import sys
import threading
import time

import chess
import chess.pgn
import cv2
import numpy as np

from .autonomous import position_key
from .avatar_director import AvatarDirector
from .board_detection import detect_board_region
from .board_geometry import BoardRegion, chess_square_to_screen, crop_squares, screen_square_to_chess
from .board_tracking import BoardMotionDetector, StableBoardTracker
from .chat_responder import LiveGameContext, StreamChatResponder
from .chess_understanding import analyze_move_story, analyze_position_facts, detect_opening
from .commentary_scheduler import CommentaryPriority, CommentaryScheduler, EmotionState
from .config import load_env_file
from .core.event_bus import EventBus, EventKind, EventPriority, RookiEvent
from .core.state_machine import (
    AppState,
    OperatingMode,
    RookiStateMachine,
    allows_assisted_moves,
    allows_automatic_moves,
)
from .highlights import HighlightLogger
from .legal_moves import board_from_recognition, legal_destinations
from .memory import RookiMemory
from .mouse_control import enable_dpi_awareness
from .move_selector import MoveSelector, PlayingStyle, SelectedMove
from .personality_profiles import ProfileManager
from .piece_recognition import PieceRecognizer, create_start_position_profile, recognize_board
from .recovery import ReconnectBackoff, SessionCheckpoint, SessionWatchdog
from .review import review_game_detailed
from .safety.action_guard import ActionGuard, ActionPreconditions
from .safety.emergency_stop import EmergencyStopController
from .screen_player import color_for_seat
from .settings import RookiSettings, discover_stockfish, discover_vosk_model
from .stockfish_engine import StockfishEngine
from .stream_chat import ChatMessage, StreamChatManager
from .stream_director import StreamDirector
from .stream_overlay import OverlayState, create_overlay_server
from .vision_diagnostics import export_vision_diagnostics

WINDOW_NAME = "Rooki - live window vision"


def _configure_safe_stdio() -> None:
    """Prevent Windows cp437/cp1252 console crashes on Unicode window titles (e.g. '•')."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _parse_mic_device(value: int | str | None) -> int | str | None:
    """Accept either an integer index, '16: Device Name', or device name string."""
    if value is None:
        return None
    if isinstance(value, int):
        return value
    raw = str(value).strip()
    if not raw or raw == "(System Default)":
        return None
    prefix, sep, _rest = raw.partition(":")
    if sep and prefix.strip().isdigit():
        return int(prefix.strip())
    if raw.isdigit():
        return int(raw)
    return raw


def _format_move_history(board: chess.Board, limit: int = 8) -> str:
    """Render the most recent moves as SAN without mutating the live board."""
    replay = board.root()
    notation: list[str] = []
    for move in board.move_stack:
        notation.append(replay.san(move))
        replay.push(move)
    return " ".join(notation[-limit:]) if notation else "No moves yet"


def detect_start_orientation(
    frame: np.ndarray,
    region: BoardRegion,
    recognizer: PieceRecognizer,
    current_orientation: str,
) -> str | None:
    """Return the flipped orientation if it yields a verified 64/64 standard Move-1 start board.

    Only triggers on a 100%-accepted standard starting position (`chess.STARTING_BOARD_FEN`),
    so mid-game boards are never falsely flipped.
    """
    flipped = "black-bottom" if current_orientation == "white-bottom" else "white-bottom"
    try:
        mapped_flip = list(crop_squares(frame, region, flipped))
        preds_flip = recognize_board(mapped_flip, recognizer)
        if not all(pred.accepted for pred in preds_flip.values()):
            return None
        symbols_flip = {sq: pred.label for sq, pred in preds_flip.items()}
        board_flip = board_from_recognition(symbols_flip, turn="white")
        if board_flip.board_fen() == chess.STARTING_BOARD_FEN:
            return flipped
    except Exception:
        return None
    return None


def _validate_region(x: int, y: int, width: int, height: int) -> BoardRegion:
    if width < 320 or height < 320:
        raise ValueError(
            "Board is too small for reliable piece recognition; select a board at least 320x320 pixels."
        )
    if not 0.85 <= width / height <= 1.15:
        raise ValueError("The selected board region should be roughly square.")
    return BoardRegion(x, y, width, height)


class BoardSelector:
    """Non-blocking click-and-drag selector used by the live preview."""

    def __init__(self) -> None:
        self.drag_start: tuple[int, int] | None = None
        self.drag_end: tuple[int, int] | None = None
        self.region: BoardRegion | None = None
        self.message = "Click and drag around the full 8x8 board"
        self.selected_square: str | None = None
        self.orientation = "white-bottom"
        self.legal_targets: list[str] = []
        self.requested_move: tuple[str, str] | None = None
        self.mouse_armed = False

    def on_mouse(self, event: int, x: int, y: int, _flags: int, _param: object) -> None:
        if event == cv2.EVENT_LBUTTONDOWN:
            if (
                self.region is not None
                and self.region.left <= x < self.region.right
                and self.region.top <= y < self.region.bottom
                and not (_flags & cv2.EVENT_FLAG_SHIFTKEY)
            ):
                col = min(7, int((x - self.region.left) * 8 / self.region.width))
                row = min(7, int((y - self.region.top) * 8 / self.region.height))
                clicked_square = screen_square_to_chess(col, row, self.orientation)
                if self.selected_square and clicked_square in self.legal_targets:
                    if self.mouse_armed:
                        self.requested_move = (self.selected_square, clicked_square)
                        self.message = f"Move queued: {self.selected_square}-{clicked_square}"
                    else:
                        self.message = "Legal destination - press M to arm mouse, then click it again"
                    return
                self.selected_square = clicked_square
                self.message = f"Selected {self.selected_square}"
                return
            self.drag_start = (x, y)
            self.drag_end = (x, y)
        elif event == cv2.EVENT_MOUSEMOVE and self.drag_start is not None:
            self.drag_end = (x, y)
        elif event == cv2.EVENT_LBUTTONUP and self.drag_start is not None:
            self.drag_end = (x, y)
            x1, y1 = self.drag_start
            x2, y2 = self.drag_end
            left, top = min(x1, x2), min(y1, y2)
            try:
                self.region = _validate_region(left, top, abs(x2 - x1), abs(y2 - y1))
                self.message = "Board selected - drag again to adjust, R to reset"
            except ValueError as exc:
                self.region = None
                self.message = str(exc)
            self.drag_start = None


def _draw_overlay(
    frame: np.ndarray,
    selector: BoardSelector,
    orientation: str,
    predictions=None,
    destinations=None,
    position_message: str = "",
) -> np.ndarray:
    preview = frame.copy()
    region = selector.region
    if region is not None:
        if selector.selected_square:
            col, row = chess_square_to_screen(selector.selected_square, orientation)
            x0, y0, x1, y1 = region.square_rect(col, row)
            cv2.rectangle(preview, (x0, y0), (x1, y1), (255, 170, 0), 3)
        for destination in destinations or []:
            col, row = chess_square_to_screen(destination, orientation)
            cx, cy = region.square_center(col, row)
            cv2.circle(
                preview,
                (cx, cy),
                max(7, min(region.width, region.height) // 45),
                (40, 230, 80),
                -1,
                cv2.LINE_AA,
            )
        cv2.rectangle(
            preview, (region.left, region.top), (region.right, region.bottom), (0, 220, 80), 2
        )
        cell_w = region.width / 8
        cell_h = region.height / 8
        font_scale = max(0.48, min(0.72, min(cell_w, cell_h) / 105))
        font_thickness = 2 if min(cell_w, cell_h) >= 55 else 1
        for i in range(1, 8):
            x = region.left + round(i * cell_w)
            y = region.top + round(i * cell_h)
            cv2.line(preview, (x, region.top), (x, region.bottom), (0, 235, 105), 2, cv2.LINE_AA)
            cv2.line(preview, (region.left, y), (region.right, y), (0, 235, 105), 2, cv2.LINE_AA)
        for row in range(8):
            for col in range(8):
                label = screen_square_to_chess(col, row, orientation)
                x0, y0, _x1, _y1 = region.square_rect(col, row)
                (text_w, text_h), baseline = cv2.getTextSize(
                    label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, font_thickness
                )
                pad_x, pad_y = 5, 4
                tag_right = min(x0 + text_w + pad_x * 2, region.right)
                tag_bottom = min(y0 + text_h + baseline + pad_y * 2, region.bottom)
                cv2.rectangle(preview, (x0, y0), (tag_right, tag_bottom), (18, 28, 24), -1)
                cv2.rectangle(preview, (x0, y0), (tag_right, tag_bottom), (0, 210, 100), 1, cv2.LINE_AA)
                cv2.putText(
                    preview, label, (x0 + pad_x, y0 + text_h + pad_y),
                    cv2.FONT_HERSHEY_SIMPLEX, font_scale, (255, 255, 255),
                    font_thickness, cv2.LINE_AA,
                )
        if predictions is not None:
            for square, prediction in predictions.items():
                col, row = chess_square_to_screen(square, orientation)
                x0, y0, x1, y1 = region.square_rect(col, row)
                nearest = prediction.alternatives[0][0] if prediction.alternatives else ""
                symbol = ("·" if prediction.label == "." else prediction.label) if prediction.accepted else "?" + nearest
                color = (80, 245, 120) if prediction.accepted else (40, 70, 255)
                scale = max(0.55, min(0.9, min(x1 - x0, y1 - y0) / 65))
                cv2.putText(
                    preview, symbol, (x0 + 7, y0 + int((y1 - y0) * 0.70)),
                    cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2, cv2.LINE_AA,
                )
                confidence_text = f"d{prediction.distance:.2f} m{prediction.margin:.2f}"
                cv2.putText(
                    preview, confidence_text, (x0 + 5, y1 - 5),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.30, color, 1, cv2.LINE_AA,
                )
    if selector.drag_start is not None and selector.drag_end is not None:
        cv2.rectangle(preview, selector.drag_start, selector.drag_end, (0, 190, 255), 2)

    hud_height = 132
    cv2.rectangle(preview, (0, 0), (preview.shape[1], hud_height), (22, 25, 24), -1)
    cv2.putText(
        preview, f"ROOKI VISION  |  {selector.message[:90]}", (14, 23),
        cv2.FONT_HERSHEY_SIMPLEX, 0.58, (255, 255, 255), 1, cv2.LINE_AA,
    )
    orientation_help = "ORIENTATION: WHITE bottom = a1 bottom-left  |  BLACK bottom = h1 bottom-left"
    cv2.putText(preview, orientation_help, (14, 49), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (120, 235, 165), 1, cv2.LINE_AA)
    cv2.putText(
        preview, "AUTO grid-verified detect | SHIFT+DRAG to adjust | O flips | D exports diagnostics",
        (14, 75), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (235, 235, 235), 1, cv2.LINE_AA,
    )
    if predictions is not None:
        confident = sum(1 for item in predictions.values() if item.accepted)
        cv2.putText(
            preview,
            f"RECOGNITION: {confident}/64 confident | click a piece to show legal destinations",
            (14, 121), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (100, 255, 150), 1, cv2.LINE_AA,
        )
    cv2.putText(
        preview, "O = flip | M = arm | P = pause | U = resume | T = rescan | D = diag | S = save | Q = quit",
        (14, 97), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (195, 205, 195), 1, cv2.LINE_AA,
    )
    if position_message:
        cv2.putText(
            preview, position_message[:110], (14, 153),
            cv2.FONT_HERSHEY_SIMPLEX, 0.48, (100, 255, 150), 1, cv2.LINE_AA,
        )
    return preview


def list_visible_windows() -> list[tuple[int, str]]:
    """List visible, reasonably sized top-level windows using Win32."""
    if sys.platform != "win32":
        raise RuntimeError("Window capture currently requires Windows 10/11.")

    user32 = ctypes.windll.user32
    windows: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def enum_callback(hwnd: wintypes.HWND, _lparam: wintypes.LPARAM) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        title_buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title_buf, length + 1)
        title = title_buf.value.strip()
        lowered = title.lower()
        if (
            not title
            or "rooki - live window vision" in lowered
            or "rooki.exe — live hud" in lowered
            or "rooki.exe — ai chess streamer control center" in lowered
            or "rooki.exe - ai chess streamer control center" in lowered
        ):
            return True
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return True
        if rect.right - rect.left < 380 or rect.bottom - rect.top < 250:
            return True
        windows.append((int(hwnd), title))
        return True

    user32.EnumWindows(enum_callback, 0)
    return windows


# Preserve original private name alias
_visible_windows = list_visible_windows


def _match_window_title(
    windows: list[tuple[int, str]], window_title: str
) -> tuple[int, str] | None:
    """Match a target window by substring, with automatic browser-suffix fallback.

    If a saved browser tab title (e.g. 'Activity • lichess.org - Brave') changed
    because the user opened a game tab, fall back to matching the app name suffix
    (e.g. 'Brave') instead of failing to launch.
    """
    needle = window_title.strip().casefold()
    if not needle:
        return None
    for hwnd, title in windows:
        if needle in title.casefold():
            return hwnd, title

    # Try matching the browser/application suffix after the last ' - ' (e.g. 'Brave', 'Chrome', 'Edge')
    if " - " in window_title:
        app_suffix = window_title.rsplit(" - ", 1)[-1].strip().casefold()
        if len(app_suffix) >= 3:
            for hwnd, title in windows:
                if app_suffix in title.casefold():
                    return hwnd, title
    return None


def _choose_window(window_title: str | None) -> tuple[int, str]:
    windows = list_visible_windows()
    if window_title:
        matched = _match_window_title(windows, window_title)
        if matched is not None:
            return matched
        choices = "\n".join(f"  - {title}" for _, title in windows) or "  (no visible windows found)"
        raise RuntimeError(
            f"No visible window matches {window_title!r}. "
            f"Make sure the browser or practice board window is open and not minimized.\n"
            f"Visible windows:\n{choices}"
        )

    if not windows:
        raise RuntimeError("No suitable visible application windows were found.")

    if not sys.stdin or not sys.stdin.isatty():
        raise RuntimeError(
            "No target window was specified. Select a Target Window in the Control Center "
            "or pass --window-title."
        )

    print("\nChoose the browser/app window Rooki should watch:")
    for index, (_hwnd, title) in enumerate(windows, start=1):
        print(f"  {index}. {title}")
    while True:
        answer = input("Window number: ").strip()
        try:
            selected = int(answer)
            if 1 <= selected <= len(windows):
                return windows[selected - 1]
        except ValueError:
            pass
        print(f"Enter a number from 1 to {len(windows)}.")


def run_live_preview(
    fps: int = 12,
    screenshot: Path | None = None,
    window_title: str | None = None,
    samples_path: Path | list[Path] | None = None,
    turn: str = "white",
    enable_mouse: bool = False,
    auto_play: bool = False,
    play_as: str = "top",
    auto_detect: bool = True,
    checkpoint_path: Path | None = Path("data/rooki_session.json"),
    floating_controls: bool = False,
    hide_preview: bool = False,
    orientation: str = "white-bottom",
    bootstrap_start: bool = False,
    voice_enabled: bool = False,
    voice_listen: bool = False,
    voice_model: Path = Path("data/vosk-model-small-en-us-0.15"),
    *,
    mode: str | None = None,
    style: str = "casual",
    stockfish_path: Path | None = None,
    overlay_enabled: bool = False,
    overlay_port: int = 8765,
    mic_device: int | str | None = None,
    tts_voice: str | None = None,
    tts_rate: int | None = None,
    tts_volume: float | None = None,
    tts_pitch: float | None = None,
    chat_platform: str | None = None,
    chat_channel: str | None = None,
    chat_reply_mode: str = "mentions_and_questions",
    chat_post_replies: bool = True,
) -> bool:
    """Capture a selected app window independently of other windows covering it."""
    _configure_safe_stdio()
    load_env_file()
    if not 1 <= fps <= 60:
        raise ValueError("FPS must be between 1 and 60.")
    if turn not in {"white", "black"}:
        raise ValueError("turn must be white or black.")
    if play_as not in {"top", "bottom", "white", "black"}:
        raise ValueError("play_as must be top, bottom, white, or black.")
    if hide_preview and not floating_controls:
        raise ValueError("--hide-preview requires --floating-controls.")
    if orientation not in {"white-bottom", "black-bottom"}:
        raise ValueError("orientation must be white-bottom or black-bottom.")
    if bootstrap_start and not auto_detect:
        raise ValueError("--bootstrap-start requires automatic board detection.")

    # Resolve operating mode cleanly while staying compatible with legacy --auto-play
    if mode is not None:
        operating_mode = OperatingMode(mode)
    elif auto_play:
        operating_mode = OperatingMode.PRACTICE_AUTOMATION
    else:
        operating_mode = OperatingMode.OBSERVE
    stream_chess_mode = (
        OperatingMode.PRACTICE_AUTOMATION if auto_play else OperatingMode.ASSISTED_PLAY
    )
    if allows_assisted_moves(operating_mode, stream_chess_mode):
        enable_mouse = True

    enable_dpi_awareness()

    try:
        from windows_capture import WindowsCapture
    except ImportError as exc:
        raise RuntimeError("Window capture dependency is missing. Run: pip install -e .") from exc

    hwnd, selected_title = _choose_window(window_title)

    controls = None
    if floating_controls:
        from .floating_controls import FloatingControls

        controls = FloatingControls()
        controls.start()
        controls.set_status("Starting Rooki for " + selected_title)
        controls.set_live_data(
            mode=operating_mode.label,
            window=selected_title[:48],
            orientation=orientation.replace("-", " ").title(),
        )

    event_bus = EventBus()
    state_machine = RookiStateMachine(
        mode=operating_mode,
        stream_chess_mode=stream_chess_mode,
        event_bus=event_bus,
    )
    emergency_stop = EmergencyStopController(event_bus=event_bus)
    event_bus.emit(EventKind.WINDOW_SELECTED, "vision", {"window_title": selected_title})

    v24_settings = RookiSettings.load()
    memory = RookiMemory()
    from .personality import RookiPersonality

    personality = RookiPersonality(
        memory=memory,
        commentary_style=v24_settings.commentary_style,
    )
    motion_detector = BoardMotionDetector()
    last_eval_white_pawns: float | None = None
    last_director_tick = 0.0
    scheduler = CommentaryScheduler(min_ambient_interval=2.5)
    sf_engine = StockfishEngine(
        discover_stockfish(stockfish_path),
        threads=v24_settings.stockfish_threads,
        hash_mb=v24_settings.stockfish_hash_mb,
    )
    move_selector = MoveSelector(
        style=PlayingStyle(style),
        engine=sf_engine if sf_engine.is_available else None,
    )

    overlay_state: OverlayState | None = None
    overlay_server = None
    if overlay_enabled or operating_mode == OperatingMode.STREAM:
        try:
            overlay_state = OverlayState()
            overlay_state.update(
                low_effects=v24_settings.low_effects_mode,
                reduced_motion=v24_settings.reduced_motion,
                potato_mode=v24_settings.potato_mode,
                overlay_target_fps=v24_settings.overlay_target_fps,
            )
            overlay_server = create_overlay_server(overlay_state, port=overlay_port)
            threading.Thread(
                target=overlay_server.serve_forever,
                name="rooki-vision-overlay",
                daemon=True,
            ).start()
            print(f"OBS Overlay running at http://127.0.0.1:{overlay_port}/overlay (and /avatar, /captions)")
        except OSError as exc:
            print(f"Could not start OBS overlay on port {overlay_port}: {exc}")

    avatar_director = AvatarDirector(
        overlay_state=overlay_state,
        low_effects=v24_settings.low_effects_mode,
        reduced_motion=v24_settings.reduced_motion,
        max_particles=v24_settings.max_particles,
    )
    avatar_director.attach(event_bus)
    highlights = HighlightLogger()
    highlights.attach(event_bus)
    profile_manager = ProfileManager(
        initial_profile=v24_settings.personality_profile,
        default_evil_duration_seconds=v24_settings.evil_mode_duration_seconds,
        teasing_intensity=v24_settings.teasing_intensity,
        event_bus=event_bus,
        overlay_state=overlay_state,
        personality=personality,
    )
    stream_director = StreamDirector(
        enabled=v24_settings.stream_director_enabled,
        minimum_idle_seconds=v24_settings.stream_director_min_idle_seconds,
        ambient_cooldown_seconds=v24_settings.stream_director_ambient_cooldown_seconds,
        quiet_mode=v24_settings.stream_director_quiet_mode,
        max_ambient_lines_per_10_minutes=v24_settings.stream_director_max_ambient_per_10m,
        scheduler=scheduler,
        event_bus=event_bus,
    )

    speech = None
    tts_status_note = ""
    if voice_enabled or voice_listen:
        try:
            from .voice import SpeechOutput

            def _on_speaking(active: bool) -> None:
                state_txt = "speaking" if active else "idle"
                stream_director.update_state(tts_busy=active)
                if overlay_state is not None:
                    overlay_state.update(avatar_state=state_txt)
                if controls is not None:
                    controls.set_live_data(
                        avatar_state=state_txt,
                        lip_mouth=("closed" if not active else "half_open"),
                        lip_rms=("0" if not active else "0.25"),
                        profile=profile_manager.active_name,
                    )

            def _on_lipsync(lip) -> None:
                if overlay_state is not None:
                    overlay_state.update(lip_rms=lip.rms, lip_mouth=lip.mouth)
                if controls is not None:
                    controls.set_live_data(
                        lip_mouth=lip.mouth,
                        lip_rms=f"{lip.rms:.3f}",
                        profile=profile_manager.active_name,
                    )

            speech = SpeechOutput(
                rate=tts_rate,
                volume=tts_volume,
                voice=tts_voice,
                pitch_semitones=tts_pitch,
                on_speaking_changed=_on_speaking,
                on_lipsync_changed=_on_lipsync,
                lipsync_enabled=v24_settings.audio_lipsync_enabled,
                lipsync_hz=v24_settings.rms_publish_hz,
                event_bus=event_bus,
            )
            profile_manager.bind(speech=speech)
        except Exception as exc:
            tts_status_note = f" (TTS unavailable: {exc})"
            print(f"Warning: Local TTS unavailable, continuing with text commentary: {exc}", flush=True)

    voice_commands: SimpleQueue = SimpleQueue()
    voice_chat_queue: SimpleQueue = SimpleQueue()
    voice_stop = threading.Event()
    voice_thread = None
    resolved_vosk = discover_vosk_model(voice_model) or voice_model
    resolved_mic = _parse_mic_device(mic_device)
    voice_state = {
        "status": (
            f"Voice: disabled{tts_status_note}"
            if not voice_listen
            else f"Starting microphone…{tts_status_note}"
        ),
        "transcript": "",
    }
    if voice_listen:
        from .voice import VoskVoiceListener

        listener = VoskVoiceListener(
            resolved_vosk,
            voice_commands.put,
            on_status=lambda value: voice_state.update(status=value),
            device=resolved_mic,
            on_transcript=lambda text: voice_state.update(transcript=text),
            is_tts_speaking=(lambda: speech.is_speaking) if speech is not None else None,
            on_conversation=voice_chat_queue.put,
        )

        def run_voice_listener() -> None:
            try:
                event_bus.emit(EventKind.VOICE_LISTENING_STARTED, "voice", {"model": str(resolved_vosk)})
                listener.run(voice_stop)
            except Exception as exc:
                voice_state["status"] = f"Voice error: {exc}"
                print(f"ROOKI VOICE ERROR: {exc}", flush=True)

        voice_thread = threading.Thread(
            target=run_voice_listener, name="rooki-voice-listener", daemon=True
        )
        voice_thread.start()

    def announce(
        line: str,
        *,
        priority: CommentaryPriority = CommentaryPriority.MOVE,
        interrupt: bool = False,
    ) -> None:
        scheduler.submit(
            line,
            emotion=personality.emotion,
            priority=priority,
            interrupt=interrupt,
        )
        item = scheduler.next_ready(
            is_speaking=(speech.is_speaking if speech is not None else False)
        )
        if item is None:
            return
        print("ROOKI:", item.text, flush=True)
        if controls is not None:
            controls.set_live_data(
                commentary=item.text,
                emotion=item.emotion.value.capitalize(),
            )
        if overlay_state is not None:
            overlay_state.update(
                message=item.text,
                mood=personality.mood,
                emotion=item.emotion.value,
                voice_active=voice_listen,
            )
        if speech is not None:
            try:
                speech.speak(item.text, item.emotion.value, interrupt=item.interrupt)
            except RuntimeError as exc:
                print(f"Voice output disabled after error: {exc}")

    selector = BoardSelector()
    selector.orientation = orientation
    if isinstance(samples_path, list):
        existing = [p for p in samples_path if p.exists()]
        recognizer = PieceRecognizer.load_many(existing) if existing else None
    else:
        default_profile = Path("data/piece_samples.json")
        fallback_profile = Path("data/piece_samples_autostart.json")
        if samples_path is not None:
            profile_path = samples_path
        elif default_profile.exists():
            profile_path = default_profile
        else:
            profile_path = fallback_profile
        recognizer = (
            PieceRecognizer.load(profile_path)
            if not bootstrap_start and profile_path and profile_path.exists()
            else None
        )

    needs_moves = allows_assisted_moves(operating_mode, stream_chess_mode)
    if needs_moves and recognizer is None and not bootstrap_start:
        if controls is not None:
            controls.stop()
        raise RuntimeError(
            "Play mode needs calibrated piece samples. Capture a board with S, run rooki.calibrate, "
            "or start a fresh game with --bootstrap-start."
        )
    if needs_moves and recognizer is not None:
        try:
            recognizer.validate_complete()
        except ValueError as exc:
            if controls is not None:
                controls.stop()
            raise RuntimeError(f"Play mode cannot start: {exc}") from exc

    latest_predictions = None
    legal_targets: list[str] = []
    last_recognition = 0.0
    last_board_detection = 0.0
    position_message = "Recognition off - calibrate a piece set first"
    current_board: chess.Board | None = None
    board_tracker = StableBoardTracker(required_frames=2)
    mouse_controller = None
    expected_position_key = None
    expected_verify_after = 0.0
    pending_proposal: SelectedMove | None = None
    last_selected_move: SelectedMove | None = None
    last_eval_text = "—"
    last_opening_name = "—"
    announced_opening = ""
    game_archived_fen: str | None = None

    game_started = not needs_moves
    auto_paused = needs_moves
    watchdog = SessionWatchdog(timeout_seconds=8.0)
    last_checkpoint_key = None
    restored_checkpoint = None
    checkpoint_checked = False
    if checkpoint_path is not None and checkpoint_path.exists():
        try:
            restored_checkpoint = SessionCheckpoint.load(checkpoint_path)
            print(f"Found local session checkpoint from {restored_checkpoint.saved_at}.")
        except ValueError as exc:
            print(f"Ignoring invalid session checkpoint: {exc}")

    def _on_emergency_stop(reason: str, _source: str) -> None:
        nonlocal auto_paused, pending_proposal, expected_position_key
        auto_paused = True
        selector.mouse_armed = False
        selector.requested_move = None
        pending_proposal = None
        expected_position_key = None
        profile_manager.on_emergency_stop()
        stream_director.update_state(emergency_stopped=True)
        scheduler.preempt_for_emergency_stop(speech)
        state_machine.emergency_stop(reason)
        selector.message = f"EMERGENCY STOP: {reason}"

    emergency_stop.add_listener(_on_emergency_stop)
    emergency_stop.bind_global_hotkey("ctrl+shift+escape")

    # Optional live multi-platform stream chat (Twitch / YouTube Live / Kick)
    chat_manager: StreamChatManager | None = None
    chat_mod_actions: SimpleQueue = SimpleQueue()
    if chat_platform and chat_channel:
        def _live_chat_context() -> LiveGameContext:
            snap_board = current_board.copy(stack=True) if current_board is not None else None
            return LiveGameContext(
                board=snap_board,
                status_text="paused" if auto_paused else operating_mode.label.lower(),
                eval_text=(last_eval_text if last_eval_text != "—" else ""),
                opening_name=(last_opening_name if last_opening_name != "—" else ""),
                last_move_san=board_tracker.last_move_san or "",
                rooki_move_san=(last_selected_move.san if last_selected_move else ""),
                last_explanation=(last_selected_move.explanation if last_selected_move else ""),
                playing_as=play_as,
                engine_name=sf_engine.engine_name if sf_engine.is_available else "Local Strategy",
            )

        chat_responder = StreamChatResponder(
            personality=personality,
            reply_mode=chat_reply_mode,
            get_context=_live_chat_context,
            memory=memory,
            viewer_memory_enabled=v24_settings.viewer_memory_enabled,
            event_bus=event_bus,
            highlights=highlights,
            profile_manager=profile_manager,
        )

        def _on_stream_comment(msg: ChatMessage) -> str | None:
            event_bus.emit(
                EventKind.STREAM_CHAT_MESSAGE_RECEIVED,
                msg.platform,
                {"author": msg.author, "text": msg.text[:160]},
            )
            decision = chat_responder.handle_message(msg)
            if decision.command_action:
                chat_mod_actions.put(decision.command_action)
            if decision.should_reply:
                if overlay_state is not None:
                    overlay_state.update(chat_highlight=f"@{msg.author}: {msg.text[:110]}")
                if decision.speak_text:
                    announce(decision.speak_text, priority=CommentaryPriority.CHAT)
                return decision.reply_text if chat_post_replies else None
            return None

        chat_manager = StreamChatManager(
            on_chat=_on_stream_comment,
            on_status=lambda st: print(f"[CHAT] {st}", flush=True),
        )
        try:
            plat = chat_platform.strip().casefold()
            if plat == "twitch":
                chat_manager.start_twitch(chat_channel, allow_chat_replies=chat_post_replies)
            elif plat == "youtube":
                chat_manager.start_youtube(chat_channel, allow_chat_replies=chat_post_replies)
            elif plat == "kick":
                chat_manager.start_kick(chat_channel, allow_chat_replies=chat_post_replies)
        except Exception as exc:
            print(f"Could not start {chat_platform} chat: {exc}", flush=True)
            chat_manager = None

    screenshot_path = screenshot or Path("data") / "rooki-window-capture.png"
    latest: dict[str, object] = {"frame": None}
    frame_lock = threading.Lock()
    capture_closed = threading.Event()
    callback_errors: list[BaseException] = []

    capture = WindowsCapture(
        cursor_capture=True,
        draw_border=False,
        minimum_update_interval=max(1, round(1000 / fps)),
        window_hwnd=hwnd,
    )

    @capture.event
    def on_frame_arrived(frame, _capture_control) -> None:
        try:
            bgr = frame.convert_to_bgr().frame_buffer.copy()
            with frame_lock:
                latest["frame"] = bgr
                watchdog.heartbeat()
        except BaseException as exc:
            callback_errors.append(exc)

    @capture.event
    def on_closed() -> None:
        capture_closed.set()
        event_bus.emit(EventKind.CAPTURE_LOST, "vision", {"window_title": selected_title})

    control = None
    preview_visible = not hide_preview
    preview_created = False

    def open_preview() -> None:
        nonlocal preview_created
        if not preview_created:
            cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
            cv2.setMouseCallback(WINDOW_NAME, selector.on_mouse)
            preview_created = True

    def close_preview() -> None:
        nonlocal preview_created
        if preview_created:
            cv2.destroyWindow(WINDOW_NAME)
            preview_created = False

    if preview_visible:
        open_preview()
    if controls is not None:
        controls.set_status("Watching " + selected_title)

    def execute_verified_move(selected: SelectedMove, active_frame: np.ndarray, *, approved: bool) -> None:
        nonlocal mouse_controller, expected_position_key, expected_verify_after
        nonlocal current_board, latest_predictions, legal_targets, last_recognition
        nonlocal pending_proposal, last_selected_move, last_eval_text

        bot_color = color_for_seat(play_as, orientation)
        pre = ActionPreconditions(
            emergency_stopped=emergency_stop.is_triggered,
            paused=auto_paused,
            mode=operating_mode,
            stream_chess_mode=stream_chess_mode,
            window_valid=not capture_closed.is_set(),
            capture_fresh=not watchdog.stale(),
            board_geometry_valid=selector.region is not None,
            position_verified=current_board is not None,
            desynchronized=board_tracker.desynchronized,
            permitted_environment=True,
            move_approved=approved,
            board=current_board,
            move_uci=selected.uci,
            player_color=bot_color,
            expected_position_pending=expected_position_key is not None,
        )
        decision = ActionGuard.check_move_action(pre)
        if not decision.allowed:
            raise ValueError(decision.reason)
        assert current_board is not None and selector.region is not None
        if mouse_controller is None:
            from .mouse_control import WindowMouseController

            mouse_controller = WindowMouseController(
                hwnd, active_frame.shape[1], active_frame.shape[0]
            )
        else:
            mouse_controller.update_frame_size(active_frame.shape[1], active_frame.shape[0])

        event_bus.emit(EventKind.MOVE_EXECUTION_STARTED, "hands", {"uci": selected.uci, "san": selected.san})
        move = mouse_controller.execute_uci(current_board, selected.uci, selector.region, orientation)
        last_selected_move = selected
        if selected.evaluation is not None:
            last_eval_text = f"{selected.evaluation.formatted_eval} ({selected.source})"
        announce(personality.own_move(current_board, move, tactics=selected.tactics))
        expected = current_board.copy()
        expected.push(move)
        if controls is not None:
            controls.set_live_data(
                rooki=selected.san,
                eval=last_eval_text,
                history=_format_move_history(expected),
            )
            controls.set_approve_ready(False)
        if overlay_state is not None:
            overlay_state.update(
                rooki_move=selected.san,
                evaluation=last_eval_text,
                eval_white_pct=(
                    round(selected.evaluation.win_chance_white * 100)
                    if selected.evaluation is not None
                    else 50
                ),
            )
        expected_position_key = position_key(expected)
        expected_verify_after = time.monotonic() + 1.25
        pending_proposal = None
        current_board = None
        latest_predictions = None
        legal_targets = []
        selector.legal_targets = []
        selector.selected_square = None
        selector.mouse_armed = False
        last_recognition = 0.0
        selector.message = f"ROOKI PLAYED {selected.san}; verifying the board..."

    print(f"Capturing window: {selected_title} (mode={operating_mode.label}, style={style})")
    print("Emergency stop hotkey: Ctrl+Shift+Esc (or click E-STOP on the HUD).")

    try:
        control = capture.start_free_threaded()
        event_bus.emit(EventKind.CAPTURE_STARTED, "vision", {"window_title": selected_title})
        delay_ms = max(1, round(1000 / fps))
        last_panel_update = 0.0
        frame: np.ndarray | None = None

        while True:
            # Handle moderator actions from Twitch / YouTube / Kick chat
            while not chat_mod_actions.empty():
                mod_action = chat_mod_actions.get()
                if mod_action == "pause":
                    auto_paused = True
                    selector.mouse_armed = False
                    pending_proposal = None
                    selector.message = "Paused by stream moderator"
                elif mod_action == "resume":
                    if not emergency_stop.is_triggered and game_started and not board_tracker.desynchronized:
                        auto_paused = False
                        selector.message = "Resumed by stream moderator"

            # Handle conversational voice queries (never trigger desktop actions)
            if voice_listen:
                while not voice_chat_queue.empty():
                    spoken_q = voice_chat_queue.get()
                    reply = personality.answer_question(
                        spoken_q,
                        board=current_board,
                        eval_text=(last_eval_text if last_eval_text != "—" else None),
                        last_move_san=board_tracker.last_move_san,
                        opening_name=(last_opening_name if last_opening_name != "—" else None),
                        explanation=(last_selected_move.explanation if last_selected_move else None),
                    )
                    announce(reply, priority=CommentaryPriority.COMMAND_REPLY, interrupt=True)

                while not voice_commands.empty():
                    voice_command = voice_commands.get()
                    event_bus.emit(
                        EventKind.VOICE_COMMAND_RECOGNIZED,
                        "voice",
                        {"name": voice_command.name, "value": voice_command.value},
                    )
                    if voice_command.name == "emergency_stop":
                        emergency_stop.trigger("Voice emergency stop", source="voice")
                        announce(
                            "Emergency stop active. Automation is halted.",
                            priority=CommentaryPriority.EMERGENCY,
                            interrupt=True,
                        )
                    elif voice_command.name == "pause":
                        auto_paused = True
                        selector.mouse_armed = False
                        pending_proposal = None
                        selector.message = "Paused by voice command"
                        announce("Okay, pausing. Say resume when you're ready.", priority=CommentaryPriority.COMMAND_REPLY, interrupt=True)
                    elif voice_command.name == "resume":
                        if emergency_stop.is_triggered:
                            announce("Emergency stop is active. Reset it in the control panel first.", priority=CommentaryPriority.COMMAND_REPLY, interrupt=True)
                        elif game_started and not board_tracker.desynchronized and expected_position_key is None:
                            auto_paused = False
                            selector.message = "Resumed by voice command"
                            announce("We're back. Let's play!", priority=CommentaryPriority.COMMAND_REPLY, interrupt=True)
                        else:
                            announce("I can't resume until the board is verified and the game is started.", priority=CommentaryPriority.COMMAND_REPLY, interrupt=True)
                    elif voice_command.name == "rescan":
                        board_tracker.reset()
                        current_board = None
                        pending_proposal = None
                        selector.message = "Rescanning board by voice command…"
                        announce("Okay, rescanning the board now.", priority=CommentaryPriority.COMMAND_REPLY, interrupt=True)
                    elif voice_command.name == "approve_move":
                        if pending_proposal is not None and frame is not None:
                            try:
                                execute_verified_move(pending_proposal, frame, approved=True)
                            except Exception as exc:
                                announce(f"Could not play move: {exc}", priority=CommentaryPriority.COMMAND_REPLY, interrupt=True)
                        else:
                            announce("There is no pending move waiting for approval.", priority=CommentaryPriority.COMMAND_REPLY, interrupt=True)
                    elif voice_command.name == "reject_move":
                        pending_proposal = None
                        if controls is not None:
                            controls.set_approve_ready(False)
                        announce("Cancelled the suggested move.", priority=CommentaryPriority.COMMAND_REPLY, interrupt=True)
                    elif voice_command.name == "explain_move":
                        msg = last_selected_move.explanation if last_selected_move else "I haven't chosen a move yet."
                        announce(msg, priority=CommentaryPriority.COMMAND_REPLY, interrupt=True)
                    elif voice_command.name == "evaluation":
                        msg = f"Verified evaluation: {last_eval_text}." if last_eval_text != "—" else "No verified engine evaluation yet."
                        announce(msg, priority=CommentaryPriority.COMMAND_REPLY, interrupt=True)
                    elif voice_command.name == "last_move":
                        msg = f"The last verified move was {board_tracker.last_move_san}." if board_tracker.last_move_san else "No verified moves yet."
                        announce(msg, priority=CommentaryPriority.COMMAND_REPLY, interrupt=True)
                    elif voice_command.name == "mute" and speech is not None:
                        speech.mute()
                    elif voice_command.name == "unmute" and speech is not None:
                        speech.unmute()
                        announce("Voice unmuted!", priority=CommentaryPriority.COMMAND_REPLY, interrupt=True)
                    elif voice_command.name == "status":
                        turn_name = "White" if current_board is None or current_board.turn == chess.WHITE else "Black"
                        announce(
                            f"I'm {'paused' if auto_paused else 'active'}. The board is "
                            f"{'verified' if current_board is not None else 'not verified yet'}, "
                            f"and it's {turn_name}'s turn.",
                            priority=CommentaryPriority.COMMAND_REPLY,
                            interrupt=True,
                        )
                    elif voice_command.name == "help":
                        announce(
                            "You can say pause, resume, rescan, status, explain move, evaluation, approve move, or emergency stop.",
                            priority=CommentaryPriority.COMMAND_REPLY,
                            interrupt=True,
                        )
                    elif voice_command.name == "set_color" and voice_command.value:
                        play_as = voice_command.value
                        selector.message = f"Rooki seat changed to {play_as}"
                        announce(f"Got it. I'll play {play_as}.", priority=CommentaryPriority.COMMAND_REPLY, interrupt=True)

            if controls is not None:
                stop_requested = False
                for command in controls.drain_commands():
                    if command == "emergency_stop":
                        emergency_stop.trigger("E-STOP clicked on HUD", source="hud")
                    elif command == "start":
                        if emergency_stop.is_triggered:
                            emergency_stop.reset()
                            state_machine.reset_emergency_stop()
                        if not needs_moves:
                            selector.message = f"Mode is {operating_mode.label}; live moves are disabled"
                        elif current_board is None or selector.region is None or board_tracker.desynchronized:
                            selector.message = "Not ready: waiting for a confidently recognized, stable board"
                        else:
                            game_started = True
                            auto_paused = False
                            selector.mouse_armed = False
                            selector.message = f"GAME STARTED - Rooki is playing as {play_as}"
                            announce(personality.game_start(), priority=CommentaryPriority.GAME_END)
                    elif command == "approve":
                        if pending_proposal is not None and frame is not None:
                            try:
                                execute_verified_move(pending_proposal, frame, approved=True)
                            except Exception as exc:
                                auto_paused = True
                                selector.message = f"Move approval failed: {exc}"
                    elif command == "rescan":
                        board_tracker.reset()
                        current_board = None
                        pending_proposal = None
                        expected_position_key = None
                        selector.message = "Rescanning board from fresh frames…"
                    elif command == "mute":
                        if speech is not None:
                            if speech.muted:
                                speech.unmute()
                                selector.message = "Voice unmuted"
                            else:
                                speech.mute()
                                selector.message = "Voice muted"
                    elif command == "export_diag":
                        path = export_vision_diagnostics(
                            Path("logs/diagnostics"),
                            orientation=orientation,
                            region=selector.region,
                            predictions=latest_predictions,
                            validation_message=position_message,
                            frame=frame,
                            events=event_bus.export_safe_history(60),
                            extra={"window_title": selected_title, "mode": operating_mode.value},
                        )
                        selector.message = f"Saved diagnostics: {path.name}"
                    elif command == "stop":
                        selector.message = "Stopped from floating controls"
                        stop_requested = True
                        break
                    elif command == "pause":
                        selector.mouse_armed = False
                        selector.requested_move = None
                        pending_proposal = None
                        auto_paused = True
                        selector.message = "PAUSED from floating controls"
                    elif command == "resume":
                        if emergency_stop.is_triggered:
                            emergency_stop.reset()
                            state_machine.reset_emergency_stop()
                        if not game_started:
                            selector.message = "Click Start Game once the board is verified"
                        elif board_tracker.desynchronized or expected_position_key is not None:
                            selector.message = "Cannot resume until board sync / move verification is resolved"
                        else:
                            auto_paused = False
                            selector.message = "RESUMED from floating controls"
                    elif command == "flip":
                        orientation = "black-bottom" if orientation == "white-bottom" else "white-bottom"
                        selector.orientation = orientation
                        selector.selected_square = None
                        selector.legal_targets = []
                        legal_targets = []
                        board_tracker.invalidate_for_orientation_flip()
                        controls.set_live_data(orientation=orientation.replace("-", " ").title())
                        selector.message = f"Orientation set to {orientation}"
                    elif command == "toggle_preview":
                        preview_visible = not preview_visible
                        if preview_visible:
                            open_preview()
                        else:
                            close_preview()
                if stop_requested:
                    break

            if callback_errors:
                raise RuntimeError(f"Window capture callback failed: {callback_errors[0]}")
            with frame_lock:
                frame = latest["frame"].copy() if latest["frame"] is not None else None

            if expected_position_key is not None and time.monotonic() > expected_verify_after + 5.0:
                selector.mouse_armed = False
                auto_paused = True
                expected_position_key = None
                event_bus.emit(EventKind.MOVE_VERIFICATION_FAILED, "hands", {"reason": "timeout"})
                selector.message = "MOVE VERIFICATION TIMED OUT - controls paused; inspect board and press T to re-sync"
            if frame is not None and watchdog.stale() and (enable_mouse or needs_moves):
                if selector.mouse_armed or not auto_paused:
                    selector.mouse_armed = False
                    auto_paused = True
                    selector.message = "STALE SCREEN CAPTURE - controls paused; press U after recovery"

            if frame is None:
                waiting = np.zeros((480, 800, 3), dtype=np.uint8)
                cv2.putText(
                    waiting, "Waiting for browser window frames...", (30, 235),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (230, 230, 230), 2, cv2.LINE_AA,
                )
                if preview_visible:
                    cv2.imshow(WINDOW_NAME, waiting)
            else:
                if auto_detect and selector.region is None and time.monotonic() - last_board_detection >= 1.0:
                    detection = detect_board_region(frame)
                    last_board_detection = time.monotonic()
                    if detection is not None:
                        selector.region = detection.region
                        event_bus.emit(
                            EventKind.BOARD_LOCATED,
                            "vision",
                            {"grid_score": detection.grid_score},
                            confidence=detection.confidence,
                        )
                        selector.message = (
                            f"Board grid verified ({detection.confidence:.0%}, grid {detection.grid_score:.2f}); "
                            "SHIFT+drag to adjust if needed"
                        )
                if bootstrap_start and recognizer is None and selector.region is not None:
                    mapped_crops = list(crop_squares(frame, selector.region, orientation))
                    try:
                        recognizer = create_start_position_profile(
                            mapped_crops, Path("data/piece_samples_autostart.json")
                        )
                        recognizer.validate_complete()
                        selector.message = "Theme bootstrapped from verified starting position!"
                        print("Created data/piece_samples_autostart.json from the visible standard starting position.")
                    except (OSError, ValueError) as exc:
                        bootstrap_start = False
                        selector.message = f"Auto-bootstrap failed safely: {exc}"
                        print(selector.message)

                if recognizer is not None and selector.region is not None:
                    now_rec = time.monotonic()
                    elapsed_rec = now_rec - last_recognition
                    fast_interval = 0.12
                    idle_interval = 0.90 if v24_settings.potato_mode else 0.55
                    should_scan = (
                        last_recognition == 0.0
                        or current_board is None
                        or (board_tracker.has_pending_candidate and elapsed_rec >= fast_interval)
                        or (elapsed_rec >= fast_interval and motion_detector.has_changed(frame, selector.region))
                        or elapsed_rec >= idle_interval
                    )
                else:
                    should_scan = False

                if should_scan and recognizer is not None and selector.region is not None:
                    try:
                        motion_detector.mark_scanned(frame, selector.region)
                        mapped = list(crop_squares(frame, selector.region, orientation))
                        latest_predictions = recognize_board(mapped, recognizer)
                        uncertain = [sq for sq, pred in latest_predictions.items() if not pred.accepted]
                        if uncertain:
                            # Before rejecting on initial lock-on, check if board is simply flipped Move-1
                            if board_tracker.board is None:
                                auto_orient = detect_start_orientation(
                                    frame, selector.region, recognizer, orientation
                                )
                                if auto_orient is not None:
                                    orientation = auto_orient
                                    selector.orientation = orientation
                                    board_tracker.invalidate_for_orientation_flip()
                                    if controls is not None:
                                        controls.set_live_data(
                                            orientation=orientation.replace("-", " ").title()
                                        )
                                    selector.message = f"Auto-detected Move-1 orientation: {orientation}!"
                                    mapped = list(crop_squares(frame, selector.region, orientation))
                                    latest_predictions = recognize_board(mapped, recognizer)
                                    uncertain = [
                                        sq for sq, pred in latest_predictions.items() if not pred.accepted
                                    ]
                        if uncertain:
                            details = []
                            for square in uncertain[:6]:
                                prediction = latest_predictions[square]
                                nearest = ", ".join(
                                    f"{label}:{distance:.2f}"
                                    for label, distance in prediction.alternatives[:2]
                                )
                                details.append(f"{square}[{nearest}]")
                            raise ValueError("Uncertain squares: " + "; ".join(details))
                        symbols = {sq: pred.label for sq, pred in latest_predictions.items()}
                        board = board_from_recognition(symbols, turn=turn)
                        if (
                            board_tracker.board is None
                            and board.board_fen() != chess.STARTING_BOARD_FEN
                        ):
                            auto_orient = detect_start_orientation(
                                frame, selector.region, recognizer, orientation
                            )
                            if auto_orient is not None:
                                orientation = auto_orient
                                selector.orientation = orientation
                                board_tracker.invalidate_for_orientation_flip()
                                if controls is not None:
                                    controls.set_live_data(
                                        orientation=orientation.replace("-", " ").title()
                                    )
                                selector.message = f"Auto-detected Move-1 orientation: {orientation}!"
                                mapped = list(crop_squares(frame, selector.region, orientation))
                                latest_predictions = recognize_board(mapped, recognizer)
                                symbols = {sq: pred.label for sq, pred in latest_predictions.items()}
                                board = board_from_recognition(symbols, turn="white")
                                turn = "white"
                        previous_trusted = board_tracker.board
                        stable_board = board_tracker.observe(board)
                        if (
                            game_started
                            and previous_trusted is not None
                            and stable_board is not None
                            and previous_trusted.board_fen() != stable_board.board_fen()
                            and stable_board.move_stack
                        ):
                            last_move = stable_board.peek()
                            bot_color = color_for_seat(play_as, orientation)
                            detected_san = previous_trusted.san(last_move)
                            mover_is_bot = previous_trusted.turn == bot_color
                            is_commentary_only = not allows_assisted_moves(operating_mode, stream_chess_mode)

                            # Fast live Stockfish eval on newly verified move (short budget for Potato PCs!)
                            prev_eval_pawns = last_eval_white_pawns
                            live_win_pct: int | None = None
                            if sf_engine.is_available and not stable_board.is_game_over():
                                try:
                                    ev_info = sf_engine.analyse(
                                        stable_board,
                                        movetime_ms=(110 if v24_settings.potato_mode else 200),
                                    )
                                    if ev_info.verified:
                                        last_eval_text = ev_info.formatted_eval
                                        live_win_pct = round(ev_info.win_chance_white * 100)
                                        if ev_info.score_white_cp is not None:
                                            last_eval_white_pawns = ev_info.score_white_cp / 100.0
                                except Exception:
                                    pass

                            story = analyze_move_story(
                                previous_trusted,
                                last_move,
                                eval_before_white_pawns=prev_eval_pawns,
                                eval_after_white_pawns=last_eval_white_pawns,
                            )

                            # Publish verified chess facts to EventBus -> live 2.5D AvatarDirector + HighlightLogger!
                            event_bus.publish(
                                RookiEvent(
                                    EventKind.MOVE_VERIFIED,
                                    "vision",
                                    payload={
                                        "san": detected_san,
                                        "uci": last_move.uci(),
                                        "capture": story.captured_piece is not None,
                                        "verified": True,
                                        "by_rooki": mover_is_bot and not is_commentary_only,
                                    },
                                )
                            )
                            if story.captured_piece is not None:
                                event_bus.publish(
                                    RookiEvent(EventKind.PIECE_CAPTURED, "vision", payload={"san": detected_san, "verified": True})
                                )
                            if any(t in {"fork", "free_piece", "pin", "discovered_check"} for t in story.tactics):
                                event_bus.publish(
                                    RookiEvent(
                                        EventKind.TACTIC_DETECTED,
                                        "vision",
                                        payload={
                                            "verified": True,
                                            "san": detected_san,
                                            "tactics": list(story.tactics),
                                            "brilliant": ("fork" in story.tactics or "discovered_check" in story.tactics),
                                        },
                                    )
                                )
                            if story.headline == "blunder":
                                event_bus.publish(
                                    RookiEvent(
                                        EventKind.BLUNDER_DETECTED,
                                        "vision",
                                        payload={"verified": True, "san": detected_san, "by_rooki": mover_is_bot and not is_commentary_only},
                                    )
                                )
                            if story.is_checkmate:
                                event_bus.publish(
                                    RookiEvent(
                                        EventKind.CHECKMATE_DETECTED,
                                        "vision",
                                        priority=EventPriority.HIGH,
                                        payload={"verified": True, "rooki_won": mover_is_bot, "san": detected_san},
                                    )
                                )
                            elif story.is_check:
                                event_bus.publish(
                                    RookiEvent(EventKind.CHECK_DETECTED, "vision", payload={"verified": True, "san": detected_san})
                                )

                            # Update StreamDirector with real verified board summary & revision
                            facts_now = analyze_position_facts(stable_board)
                            side_now = "White" if stable_board.turn == chess.WHITE else "Black"
                            mat_pawns = facts_now.material_white_pawns
                            mat_lbl = f"White +{mat_pawns}" if mat_pawns > 0 else (f"Black +{abs(mat_pawns)}" if mat_pawns < 0 else "Equal material")
                            if last_eval_text == "—":
                                last_eval_text = mat_lbl
                            stream_director.update_state(
                                context_revision=stable_board.ply(),
                                game_uncertain=False,
                                move_pending=False,
                                game_phase=facts_now.phase,
                                verified_position_summary=f"{side_now} to move after {detected_san} ({last_eval_text}).",
                                profile=profile_manager.active_profile,
                            )

                            # Narrate BOTH sides in Observe/Analysis/Stream mode, or opponent's moves in Play mode!
                            if (not mover_is_bot) or is_commentary_only:
                                event_bus.emit(EventKind.OPPONENT_MOVE_DETECTED, "vision", {"san": detected_san})
                                if controls is not None:
                                    controls.set_live_data(
                                        detected=detected_san,
                                        eval=last_eval_text,
                                        history=_format_move_history(stable_board),
                                    )
                                if overlay_state is not None:
                                    win_pct = (
                                        live_win_pct
                                        if live_win_pct is not None
                                        else max(8, min(92, round(50 + mat_pawns * 4)))
                                    )
                                    overlay_state.update(
                                        last_move=detected_san,
                                        evaluation=last_eval_text,
                                        eval_white_pct=win_pct,
                                    )
                                line = personality.narrate_verified_move(
                                    previous_trusted,
                                    last_move,
                                    by_rooki=False,
                                    eval_before_white_pawns=prev_eval_pawns,
                                    eval_after_white_pawns=last_eval_white_pawns,
                                    commentary_style=v24_settings.commentary_style,
                                )
                                announce(line)
                        current_board = stable_board
                        if stable_board is None:
                            stream_director.update_state(game_uncertain=True)
                            selector.mouse_armed = False
                            legal_targets = []
                            selector.legal_targets = []
                            if board_tracker.desynchronized:
                                auto_paused = True
                                position_message = f"BOARD OUT OF SYNC - {board_tracker.last_error}"
                            else:
                                position_message = "Checking board stability - waiting for a second matching frame"
                        else:
                            event_bus.emit(EventKind.POSITION_VERIFIED, "vision", {"fen": stable_board.fen()})
                            opening = detect_opening(stable_board)
                            if opening is not None:
                                last_opening_name = f"{opening.name} ({opening.eco})"
                                if opening.name != announced_opening and stable_board.ply() >= 3:
                                    announced_opening = opening.name
                                    announce(
                                        personality.opening_comment(opening.name),
                                        priority=CommentaryPriority.AMBIENT,
                                    )
                            if not checkpoint_checked:
                                checkpoint_checked = True
                                if (
                                    restored_checkpoint is not None
                                    and restored_checkpoint.board.board_fen() == stable_board.board_fen()
                                    and restored_checkpoint.board.turn
                                    == (chess.WHITE if turn == "white" else chess.BLACK)
                                    and restored_checkpoint.metadata.get("window_title") == selected_title
                                ):
                                    board_tracker.restore(restored_checkpoint.board)
                                    stable_board = board_tracker.board
                                    current_board = stable_board
                                    last_checkpoint_key = position_key(stable_board)
                                    selector.message = "RESTORED last verified session history from local checkpoint"
                            assert stable_board is not None
                            turn = "white" if stable_board.turn == chess.WHITE else "black"
                            if checkpoint_path is not None:
                                key = position_key(stable_board)
                                if key != last_checkpoint_key:
                                    try:
                                        SessionCheckpoint.save(
                                            checkpoint_path,
                                            stable_board,
                                            {
                                                "window_title": selected_title,
                                                "orientation": orientation,
                                                "mode": operating_mode.value,
                                            },
                                        )
                                        last_checkpoint_key = key
                                    except OSError as exc:
                                        selector.message = f"Checkpoint save failed: {exc}"
                            legal_targets = (
                                legal_destinations(stable_board, selector.selected_square)
                                if selector.selected_square
                                else []
                            )
                            selector.legal_targets = legal_targets
                            side_to_move = "White" if stable_board.turn == chess.WHITE else "Black"
                            if controls is not None:
                                controls.set_live_data(
                                    board=f"Verified • {side_to_move} to move • 64/64 accepted",
                                    opening=last_opening_name,
                                )
                            if overlay_state is not None:
                                last_uci = stable_board.peek().uci() if stable_board.move_stack else ""
                                overlay_state.update(
                                    turn=side_to_move,
                                    opening=(last_opening_name if last_opening_name != "—" else ""),
                                    status="Paused" if auto_paused else operating_mode.label,
                                    fen=stable_board.fen(),
                                    last_move_uci=last_uci,
                                    orientation=orientation,
                                )
                            if expected_position_key is not None and time.monotonic() >= expected_verify_after:
                                if position_key(stable_board) == expected_position_key:
                                    position_message = "MOVE VERIFIED - stable board matches expected position"
                                    selector.message = position_message
                                    expected_position_key = None
                                    event_bus.emit(EventKind.MOVE_EXECUTION_COMPLETED, "hands", {"verified": True})
                                else:
                                    position_message = "MOVE NOT VERIFIED - stable board differs; controls paused"
                                    selector.message = position_message
                                    selector.mouse_armed = False
                                    auto_paused = True
                                    expected_position_key = None
                                    event_bus.emit(EventKind.MOVE_VERIFICATION_FAILED, "hands", {"reason": "mismatch"})
                            else:
                                position_message = f"Stable position | 64/64 confident"

                            # Auto-archive finished game once
                            if stable_board.is_game_over() and stable_board.move_stack and game_archived_fen != stable_board.fen():
                                game_archived_fen = stable_board.fen()
                                res = stable_board.result(claim_draw=True)
                                pgn = str(chess.pgn.Game.from_board(stable_board))
                                gid = memory.save_game(res, pgn, stable_board.ply())
                                rev = review_game_detailed(pgn, stockfish_path=sf_engine.path)
                                for lesson in rev.lessons[:3]:
                                    memory.add_lesson(lesson, gid)
                                for theme in rev.recurring_themes:
                                    memory.record_pattern(theme, rev.lessons[0] if rev.lessons else "")
                                status_tag = "mate" if stable_board.is_checkmate() else "draw"
                                bot_color = color_for_seat(play_as, orientation)
                                rooki_won: bool | None = None
                                if stable_board.is_checkmate():
                                    winner_color = not stable_board.turn
                                    rooki_won = (winner_color == bot_color)
                                announce(
                                    personality.game_end(status_tag, rooki_won=rooki_won),
                                    priority=CommentaryPriority.GAME_END,
                                    interrupt=True,
                                )
                    except ValueError as exc:
                        board_tracker.reject_candidate()
                        current_board = None
                        legal_targets = []
                        selector.legal_targets = []
                        position_message = f"Position uncertain: {exc}"
                        event_bus.emit(EventKind.POSITION_REJECTED, "vision", {"reason": str(exc)})
                    last_recognition = time.monotonic()

                # Periodic timed Evil mode expiry & zero-dead-air Stream Director tick
                now_dir = time.monotonic()
                if now_dir - last_director_tick >= 2.0:
                    last_director_tick = now_dir
                    profile_manager.check_expiry()
                    if not auto_paused and not emergency_stop.is_triggered:
                        stream_director.update_state(
                            tts_busy=(speech.is_speaking if speech is not None else False),
                            game_uncertain=(current_board is None),
                            profile=profile_manager.active_profile,
                        )
                        dir_dec = stream_director.evaluate()
                        if dir_dec.submitted:
                            ready_item = scheduler.next_ready(
                                is_speaking=(speech.is_speaking if speech is not None else False)
                            )
                            if ready_item is not None:
                                announce(ready_item.text, priority=CommentaryPriority.AMBIENT)

                # Move planning & execution (Practice Automation or Assisted Play)
                if (
                    needs_moves
                    and game_started
                    and not auto_paused
                    and not emergency_stop.is_triggered
                    and expected_position_key is None
                    and current_board is not None
                    and selector.region is not None
                    and not current_board.is_game_over()
                ):
                    bot_color = color_for_seat(play_as, orientation)
                    if current_board.turn == bot_color:
                        auto_allowed = allows_automatic_moves(operating_mode, stream_chess_mode)
                        if auto_allowed:
                            try:
                                selected = move_selector.select_move(current_board)
                                execute_verified_move(selected, frame, approved=True)
                            except Exception as exc:
                                auto_paused = True
                                selector.mouse_armed = False
                                selector.message = f"AUTO-PLAY PAUSED: {exc}"
                        elif pending_proposal is None:
                            try:
                                pending_proposal = move_selector.select_move(current_board)
                                last_selected_move = pending_proposal
                                if pending_proposal.evaluation is not None:
                                    last_eval_text = f"{pending_proposal.evaluation.formatted_eval} ({pending_proposal.source})"
                                selector.message = (
                                    f"SUGGESTED: {pending_proposal.san} — Click Approve Move or say 'approve move'"
                                )
                                if controls is not None:
                                    controls.set_approve_ready(True, move_label=pending_proposal.san)
                                    controls.set_live_data(
                                        rooki=f"Proposed: {pending_proposal.san}",
                                        eval=last_eval_text,
                                    )
                                announce(
                                    f"I suggest {pending_proposal.san}. {pending_proposal.explanation}",
                                    priority=CommentaryPriority.MOVE,
                                )
                            except Exception as exc:
                                selector.message = f"Suggestion failed: {exc}"

                if selector.requested_move is not None:
                    source, destination = selector.requested_move
                    selector.requested_move = None
                    if not enable_mouse or emergency_stop.is_triggered:
                        selector.message = "Mouse control is disabled or emergency-stopped"
                    elif not selector.mouse_armed:
                        selector.message = "Mouse is disarmed - press M before choosing a destination"
                    elif current_board is None or selector.region is None:
                        selector.message = "Cannot move: waiting for a valid recognized board"
                    else:
                        try:
                            if mouse_controller is None:
                                from .mouse_control import WindowMouseController

                                mouse_controller = WindowMouseController(
                                    hwnd, frame.shape[1], frame.shape[0]
                                )
                            uci = f"{source}{destination}"
                            move = mouse_controller.execute_uci(current_board, uci, selector.region, orientation)
                            expected = current_board.copy()
                            expected.push(move)
                            expected_position_key = position_key(expected)
                            expected_verify_after = time.monotonic() + 1.25
                            turn = "black" if turn == "white" else "white"
                            current_board = None
                            latest_predictions = None
                            legal_targets = []
                            selector.legal_targets = []
                            selector.selected_square = None
                            selector.mouse_armed = False
                            last_recognition = 0.0
                            selector.message = f"Sent {uci}; checking that the board updated"
                        except Exception as exc:
                            selector.mouse_armed = False
                            selector.message = f"Move cancelled: {exc}"

                if preview_visible:
                    cv2.imshow(
                        WINDOW_NAME,
                        _draw_overlay(
                            frame, selector, orientation,
                            latest_predictions, legal_targets, position_message,
                        ),
                    )

            if controls is not None and time.monotonic() - last_panel_update >= 0.4:
                ready_to_start, ready_reason = state_machine.readiness_explanation(
                    window_selected=True,
                    board_located=selector.region is not None,
                    calibration_loaded=recognizer is not None,
                    position_verified=current_board is not None,
                    desynchronized=board_tracker.desynchronized,
                    game_started=game_started,
                )
                controls.set_ready(ready_to_start, reason=ready_reason)
                if emergency_stop.is_triggered:
                    panel_status = f"EMERGENCY STOP • {emergency_stop.reason}"
                elif ready_to_start:
                    panel_status = "Board verified • ready to start"
                else:
                    panel_status = position_message if recognizer is not None else selector.message
                if auto_paused and not emergency_stop.is_triggered:
                    panel_status = "Paused • " + panel_status
                controls.set_status(panel_status)
                board_display = position_message
                if current_board is not None:
                    side_to_move = "White" if current_board.turn == chess.WHITE else "Black"
                    board_display = f"Verified • {side_to_move} to move • 64/64 accepted"
                voice_display = voice_state["status"]
                if voice_state["transcript"]:
                    voice_display += f" | Heard: {voice_state['transcript'][:48]}"
                controls.set_live_data(
                    board=board_display,
                    voice=voice_display,
                    eval=last_eval_text,
                    opening=last_opening_name,
                )
                last_panel_update = time.monotonic()

            if preview_visible:
                key = cv2.waitKey(delay_ms) & 0xFF
            else:
                # Avoid a 100% CPU spin loop when no OpenCV preview window exists.
                time.sleep(delay_ms / 1000.0)
                key = 255
            if key in (ord("q"), 27):
                break
            if key == ord("o"):
                orientation = "black-bottom" if orientation == "white-bottom" else "white-bottom"
                selector.orientation = orientation
                selector.selected_square = None
                board_tracker.invalidate_for_orientation_flip()
                selector.message = f"Orientation set to {orientation}"
            elif key == ord("r"):
                selector.region = None
                selector.selected_square = None
                latest_predictions = None
                legal_targets = []
                selector.drag_start = selector.drag_end = None
                selector.message = "Selection cleared - drag around the full 8x8 board"
            elif key == ord("t"):
                turn = "black" if turn == "white" else "white"
                board_tracker.reset()
                auto_paused = False
                current_board = None
                pending_proposal = None
                selector.mouse_armed = False
                selector.selected_square = None
                selector.legal_targets = []
                selector.message = f"Manual re-sync: assuming {turn} to move; press T again to toggle"
            elif key == ord("m") and enable_mouse:
                if expected_position_key is not None:
                    selector.mouse_armed = False
                    selector.message = "Waiting for the previous move to be verified"
                else:
                    selector.mouse_armed = not selector.mouse_armed
                    selector.message = (
                        "MOUSE ARMED - click a legal destination" if selector.mouse_armed else "Mouse disarmed"
                    )
            elif key == ord("p"):
                selector.mouse_armed = False
                selector.requested_move = None
                auto_paused = True
                selector.message = "PAUSED - auto-play and mouse disarmed"
            elif key == ord("u") and needs_moves:
                if emergency_stop.is_triggered:
                    selector.message = "Emergency stop active — reset via HUD first"
                elif board_tracker.desynchronized or expected_position_key is not None:
                    selector.message = "Cannot resume: resolve board sync / move verification first"
                else:
                    auto_paused = False
                    selector.message = "AUTO-PLAY RESUMED"
            elif key == ord("d"):
                path = export_vision_diagnostics(
                    Path("logs/diagnostics"),
                    orientation=orientation,
                    region=selector.region,
                    predictions=latest_predictions,
                    validation_message=position_message,
                    frame=frame,
                    events=event_bus.export_safe_history(60),
                )
                selector.message = f"Diagnostics saved: {path.name}"
            elif key == ord("s"):
                if frame is None:
                    selector.message = "No browser frame available yet"
                else:
                    screenshot_path.parent.mkdir(parents=True, exist_ok=True)
                    if cv2.imwrite(str(screenshot_path), frame):
                        print(f"Screenshot saved to {screenshot_path}")
                        selector.message = f"Screenshot saved: {screenshot_path}"
                    else:
                        selector.message = "Could not save screenshot; check folder permissions"

            if capture_closed.is_set():
                selector.message = "The selected browser window was closed"
                break
    finally:
        highlights.detach()
        avatar_director.detach()
        emergency_stop.unbind_global_hotkey()
        if chat_manager is not None:
            chat_manager.stop()
        sf_engine.close()
        if voice_listen:
            voice_stop.set()
            if voice_thread is not None:
                voice_thread.join(timeout=2)
        if speech is not None:
            speech.close()
        if overlay_server is not None:
            try:
                overlay_server.shutdown()
                overlay_server.server_close()
            except Exception:
                pass
        if control is not None:
            control.stop()
            control.wait()
        if controls is not None:
            controls.stop()
        cv2.destroyAllWindows()

    closed_by_capture = capture_closed.is_set()
    if selector.region:
        r = selector.region
        print(
            f"Selected board (window-relative): left={r.left}, top={r.top}, "
            f"width={r.width}, height={r.height}"
        )
    else:
        print("No board region selected.")
    return closed_by_capture


def main() -> None:
    parser = argparse.ArgumentParser(description="Rooki v2.0 screen-first AI chess streamer")
    parser.add_argument("--fps", type=int, default=12, help="Preview rate, 1-60 (default: 12)")
    parser.add_argument("--window-title", help="Select a visible window by title substring")
    parser.add_argument("--screenshot", type=Path, help="Path used when pressing S to save frame.")
    parser.add_argument("--samples", type=Path, action="append", help="Calibration JSON profile (repeatable).")
    parser.add_argument("--turn", choices=("white", "black"), default="white")
    parser.add_argument("--enable-mouse", action="store_true")
    parser.add_argument("--auto-play", action="store_true")
    parser.add_argument(
        "--mode",
        choices=("observe", "analysis", "assisted_play", "practice_automation", "stream"),
        help="Operating mode (defaults to practice_automation if --auto-play else observe).",
    )
    parser.add_argument(
        "--style",
        choices=tuple(s.value for s in PlayingStyle),
        default="casual",
        help="Chess playing style.",
    )
    parser.add_argument("--stockfish", type=Path, help="Optional Stockfish executable path.")
    parser.add_argument("--overlay", action="store_true", help="Serve local OBS overlays on 127.0.0.1.")
    parser.add_argument("--overlay-port", type=int, default=8765)
    parser.add_argument("--chat-platform", choices=("twitch", "youtube", "kick"), help="Connect live stream chat reader.")
    parser.add_argument("--chat-channel", help="Twitch channel name, YouTube Live URL/ID, or Kick channel slug.")
    parser.add_argument(
        "--chat-reply-mode",
        choices=("commands_only", "mentions_and_questions", "active_streamer"),
        default="mentions_and_questions",
    )
    parser.add_argument("--no-chat-post", action="store_true", help="Read & speak replies only; do not post text in chat.")
    parser.add_argument("--no-checkpoint", action="store_true")
    parser.add_argument("--checkpoint", type=Path, default=Path("data/rooki_session.json"))
    parser.add_argument("--reconnect", action="store_true")
    parser.add_argument("--no-auto-detect", action="store_true")
    parser.add_argument("--floating-controls", action="store_true")
    parser.add_argument("--hide-preview", action="store_true")
    parser.add_argument("--orientation", choices=("white-bottom", "black-bottom"), default="white-bottom")
    parser.add_argument("--bootstrap-start", action="store_true")
    parser.add_argument("--voice", action="store_true")
    parser.add_argument("--voice-listen", action="store_true")
    parser.add_argument("--voice-model", type=Path, default=Path("data/vosk-model-small-en-us-0.15"))
    parser.add_argument("--mic-device", help="Optional microphone index or name (e.g. '16' or '16: Realtek').")
    parser.add_argument("--tts-voice", help="Optional Neural or installed Windows TTS voice name.")
    parser.add_argument("--tts-rate", type=int, help="Optional TTS speech rate (WPM).")
    parser.add_argument("--tts-volume", type=float, help="Optional TTS volume (0.0-1.0).")
    parser.add_argument("--tts-pitch", type=float, help="Optional cute girl voice pitch lift in semitones (e.g. 2.8).")
    parser.add_argument("--play-as", choices=("top", "bottom", "white", "black"), default="top")
    args = parser.parse_args()
    if args.reconnect and not args.window_title:
        parser.error("--reconnect requires --window-title so recovery can select the same window unattended.")

    def run_once() -> bool:
        return run_live_preview(
            args.fps, args.screenshot, args.window_title, args.samples,
            args.turn, args.enable_mouse, args.auto_play, args.play_as,
            not args.no_auto_detect,
            None if args.no_checkpoint else args.checkpoint,
            args.floating_controls, args.hide_preview,
            args.orientation, args.bootstrap_start, args.voice,
            args.voice_listen, args.voice_model,
            mode=args.mode,
            style=args.style,
            stockfish_path=args.stockfish,
            overlay_enabled=args.overlay,
            overlay_port=args.overlay_port,
            mic_device=args.mic_device,
            tts_voice=args.tts_voice,
            tts_rate=args.tts_rate,
            tts_volume=args.tts_volume,
            tts_pitch=args.tts_pitch,
            chat_platform=args.chat_platform,
            chat_channel=args.chat_channel,
            chat_reply_mode=args.chat_reply_mode,
            chat_post_replies=not args.no_chat_post,
        )

    if not args.reconnect:
        run_once()
        return

    backoff = ReconnectBackoff()
    while True:
        try:
            disconnected = run_once()
            if not disconnected:
                break
            backoff.reset()
        except KeyboardInterrupt:
            print("Reconnect supervisor stopped by user.")
            break
        except Exception as exc:
            print(f"Capture session interrupted: {exc}")
        delay = backoff.next_delay()
        print(f"Retrying capture in {delay:.0f}s. Press Ctrl+C to stop.")
        time.sleep(delay)


if __name__ == "__main__":
    main()
