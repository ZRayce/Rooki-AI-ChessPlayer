"""Continuous, occlusion-independent capture of a selected Windows application window.

Rooki captures the browser window itself with Windows Graphics Capture (WGC),
so the preview can overlap the browser without hiding the captured pixels.
"""
from __future__ import annotations

import argparse
from queue import SimpleQueue
import ctypes
from ctypes import wintypes
from pathlib import Path
import threading
import time

import chess

from .board_geometry import BoardRegion, screen_square_to_chess, chess_square_to_screen, crop_squares
from .board_detection import detect_board_region
from .piece_recognition import PieceRecognizer, recognize_board, create_start_position_profile
from .legal_moves import board_from_recognition, legal_destinations
from .board_tracking import StableBoardTracker
from .screen_player import color_for_seat, plan_screen_move
from .autonomous import position_key
from .recovery import ReconnectBackoff, SessionCheckpoint, SessionWatchdog

import cv2
import numpy as np

WINDOW_NAME = "Rooki - live window vision"


def _format_move_history(board: chess.Board, limit: int = 8) -> str:
    """Render the most recent moves as SAN without mutating the live board."""
    replay = board.root()
    notation: list[str] = []
    for move in board.move_stack:
        notation.append(replay.san(move))
        replay.push(move)
    return " ".join(notation[-limit:]) if notation else "No moves yet"


def _validate_region(x: int, y: int, width: int, height: int) -> BoardRegion:
    if width < 320 or height < 320:
        raise ValueError("Board is too small for reliable piece recognition; select a board at least 320x320 pixels.")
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
            if (self.region is not None and self.region.left <= x < self.region.right
                    and self.region.top <= y < self.region.bottom
                    and not (_flags & cv2.EVENT_FLAG_SHIFTKEY)):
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


def _draw_overlay(frame: np.ndarray, selector: BoardSelector, orientation: str, predictions=None, destinations=None, position_message: str = "") -> np.ndarray:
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
            cv2.circle(preview, (cx, cy), max(7, min(region.width, region.height) // 45), (40, 230, 80), -1, cv2.LINE_AA)
        cv2.rectangle(preview, (region.left, region.top),
                      (region.right, region.bottom), (0, 220, 80), 2)
        # Use stronger grid lines and high-contrast coordinate tags. The old
        # 0.32 font was too tiny once the browser preview was scaled to fit.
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
                cv2.rectangle(preview, (x0, y0), (tag_right, tag_bottom),
                              (18, 28, 24), -1)
                cv2.rectangle(preview, (x0, y0), (tag_right, tag_bottom),
                              (0, 210, 100), 1, cv2.LINE_AA)
                cv2.putText(preview, label, (x0 + pad_x, y0 + text_h + pad_y),
                            cv2.FONT_HERSHEY_SIMPLEX, font_scale, (255, 255, 255),
                            font_thickness, cv2.LINE_AA)
        # Show the actual classifier output in every square. A detected outer
        # rectangle is not proof that piece recognition or orientation is right.
        if predictions is not None:
            for square, prediction in predictions.items():
                col, row = chess_square_to_screen(square, orientation)
                x0, y0, x1, y1 = region.square_rect(col, row)
                nearest = prediction.alternatives[0][0] if prediction.alternatives else ""
                symbol = ("·" if prediction.label == "." else prediction.label) if prediction.accepted else "?" + nearest
                color = (80, 245, 120) if prediction.accepted else (40, 70, 255)
                scale = max(0.55, min(0.9, min(x1 - x0, y1 - y0) / 65))
                cv2.putText(preview, symbol, (x0 + 7, y0 + int((y1-y0)*0.70)),
                            cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2, cv2.LINE_AA)
                confidence_text = f"d{prediction.distance:.2f} m{prediction.margin:.2f}"
                cv2.putText(preview, confidence_text, (x0 + 5, y1 - 5),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.30, color, 1, cv2.LINE_AA)
    if selector.drag_start is not None and selector.drag_end is not None:
        cv2.rectangle(preview, selector.drag_start, selector.drag_end, (0, 190, 255), 2)

    # A larger, plain-language HUD keeps the controls readable without
    # requiring the user to remember keyboard shortcuts.
    hud_height = 132
    cv2.rectangle(preview, (0, 0), (preview.shape[1], hud_height), (22, 25, 24), -1)
    cv2.putText(preview, f"ROOKI VISION  |  {selector.message[:90]}", (14, 23),
                cv2.FONT_HERSHEY_SIMPLEX, 0.58, (255, 255, 255), 1, cv2.LINE_AA)
    orientation_help = (
        "ORIENTATION: WHITE bottom = a1 bottom-left  |  BLACK bottom = h1 bottom-left"
    )
    cv2.putText(preview, orientation_help, (14, 49),
                cv2.FONT_HERSHEY_SIMPLEX, 0.48, (120, 235, 165), 1, cv2.LINE_AA)
    cv2.putText(preview, "AUTO board detect | SHIFT+DRAG to adjust | O flips coordinates",
                (14, 75), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (235, 235, 235), 1, cv2.LINE_AA)
    if predictions is not None:
        confident = sum(1 for item in predictions.values() if item.accepted)
        cv2.putText(preview, f"RECOGNITION: {confident}/64 confident | click a piece to show legal destinations",
                    (14, 121), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (100, 255, 150), 1, cv2.LINE_AA)
    cv2.putText(preview, "O = flip | M = arm/disarm | P = pause | R = reset | S = save | Q = quit",
                (14, 97), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (195, 205, 195), 1, cv2.LINE_AA)
    if position_message:
        cv2.putText(preview, position_message[:110], (14, 153),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.48, (100, 255, 150), 1, cv2.LINE_AA)
    return preview


def _visible_windows() -> list[tuple[int, str]]:
    """List visible, reasonably sized top-level windows using Win32."""
    if __import__("sys").platform != "win32":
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
        if not title or "rooki - live window vision" in title.lower():
            return True
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return True
        if rect.right - rect.left < 400 or rect.bottom - rect.top < 250:
            return True
        windows.append((int(hwnd), title))
        return True

    user32.EnumWindows(enum_callback, 0)
    return windows


def _choose_window(window_title: str | None) -> tuple[int, str]:
    windows = _visible_windows()
    if window_title:
        matches = [(hwnd, title) for hwnd, title in windows
                   if window_title.casefold() in title.casefold()]
        if not matches:
            choices = "\n".join(f"  - {title}" for _, title in windows)
            raise RuntimeError(
                f"No visible window title contains {window_title!r}. "
                f"Visible windows:\n{choices}"
            )
        return matches[0]

    if not windows:
        raise RuntimeError("No suitable visible application windows were found.")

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


def run_live_preview(fps: int = 12, screenshot: Path | None = None,
                     window_title: str | None = None, samples_path: Path | list[Path] | None = None,
                     turn: str = "white", enable_mouse: bool = False,
                     auto_play: bool = False, play_as: str = "top",
                     auto_detect: bool = True, checkpoint_path: Path | None = Path("data/rooki_session.json"),
                     floating_controls: bool = False, hide_preview: bool = False,
                     orientation: str = "white-bottom", bootstrap_start: bool = False,
                     voice_enabled: bool = False, voice_listen: bool = False,
                     voice_model: Path = Path("data/vosk-model-small-en-us-0.15")) -> bool:
    """Capture a selected app window independently of other windows covering it."""
    if not 1 <= fps <= 60:
        raise ValueError("FPS must be between 1 and 60.")
    if turn not in {"white", "black"}:
        raise ValueError("turn must be white or black.")
    if play_as not in {"top", "bottom", "white", "black"}:
        raise ValueError("play_as must be top, bottom, white, or black.")
    if auto_play:
        enable_mouse = True
    if hide_preview and not floating_controls:
        raise ValueError("--hide-preview requires --floating-controls.")
    if orientation not in {"white-bottom", "black-bottom"}:
        raise ValueError("orientation must be white-bottom or black-bottom.")
    if bootstrap_start and not auto_detect:
        raise ValueError("--bootstrap-start requires automatic board detection.")

    try:
        from windows_capture import WindowsCapture
    except ImportError as exc:
        raise RuntimeError(
            "Window capture dependency is missing. Run: pip install -e ."
        ) from exc

    hwnd, selected_title = _choose_window(window_title)
    from .personality import RookiPersonality
    personality = RookiPersonality()
    speech = None
    if voice_enabled or voice_listen:
        from .voice import SpeechOutput
        speech = SpeechOutput()
    voice_commands: SimpleQueue = SimpleQueue()
    voice_stop = threading.Event()
    voice_thread = None
    voice_state = {"status": "Voice: disabled" if not voice_listen else "Starting microphone…"}
    if voice_listen:
        from .voice import VoskVoiceListener
        listener = VoskVoiceListener(
            voice_model, voice_commands.put,
            on_status=lambda value: voice_state.update(status=value),
        )

        def run_voice_listener() -> None:
            try:
                listener.run(voice_stop)
            except Exception as exc:
                voice_state["status"] = f"Voice error: {exc}"
                print(f"ROOKI VOICE ERROR: {exc}", flush=True)

        voice_thread = threading.Thread(
            target=run_voice_listener, name="rooki-voice-listener", daemon=True
        )
        voice_thread.start()

    def announce(line: str) -> None:
        print("ROOKI:", line, flush=True)
        if controls is not None:
            controls.set_live_data(commentary=line)
        if speech is not None:
            try:
                speech.speak(line, personality.mood)
            except RuntimeError as exc:
                print(f"Voice output disabled after error: {exc}")
    selector = BoardSelector()
    selector.orientation = orientation
    if isinstance(samples_path, list):
        recognizer = PieceRecognizer.load_many(
            path for path in samples_path if path.exists()
        ) if any(path.exists() for path in samples_path) else None
    else:
        default_profile = Path("data/piece_samples_autostart.json")
        profile_path = samples_path if samples_path is not None else default_profile
        recognizer = (
            PieceRecognizer.load(profile_path)
            if not bootstrap_start and profile_path and profile_path.exists()
            else None
        )
    if auto_play and recognizer is None and not bootstrap_start:
        raise RuntimeError("Auto-play needs calibrated piece samples. Capture a board with S, run rooki.calibrate, then pass --samples data/piece_samples.json.")
    if auto_play and recognizer is not None:
        try:
            recognizer.validate_complete()
        except ValueError as exc:
            raise RuntimeError(f"Auto-play cannot start: {exc}") from exc
    latest_predictions = None
    legal_targets: list[str] = []
    last_recognition = 0.0
    last_board_detection = 0.0
    position_message = "Recognition off - calibrate a piece set first"
    current_board = None
    board_tracker = StableBoardTracker(required_frames=2)
    mouse_controller = None
    expected_position_key = None
    expected_verify_after = 0.0
    # Auto-play is deliberately gated behind the floating Start Game button.
    game_started = not auto_play
    auto_paused = auto_play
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

    control = None
    controls = None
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

    # In compact mode, do not create an invisible OpenCV window. Some OpenCV
    # backends leave a blank, focus-stealing window behind even when VISIBLE=0.
    if preview_visible:
        open_preview()
    if floating_controls:
        from .floating_controls import FloatingControls
        controls = FloatingControls()
        controls.start()
        controls.set_status("Watching " + selected_title)
    print(f"Capturing window: {selected_title}")
    print("WGC capture is independent of preview overlap.")
    if auto_detect:
        print("AUTO-DETECT: Rooki looks for a large square board; hold SHIFT and drag to adjust.")
    else:
        print("ON SCREEN: drag around the full 8x8 board to select it manually.")
    print("WHITE bottom = a1 bottom-left. BLACK bottom = h1 bottom-left.")
    print("O = flip | T = toggle side-to-move and re-sync | R = clear | S = screenshot | Q/ESC = quit.")
    if recognizer:
        counts = recognizer.sample_counts
        print(f"Loaded {len(recognizer.samples)} piece samples; side to move: {turn}.")
        print("Calibration coverage: " + " ".join(
            f"{label}:{counts[label]}" for label in ".pnbrqkPNBRQK"
        ))
        thin = [label for label, count in counts.items() if count < 3]
        if thin:
            print("Calibration tip: add 2+ more varied examples for: " + " ".join(thin))
        print("Click a piece to show legal destinations.")
        if auto_play:
            print(f"AUTO-PLAY enabled for the {play_as} seat. Rooki waits for a stable recognized board.")
            print("P = pause | U = resume | T = re-sync after a missed move.")
        elif enable_mouse:
            print("Mouse control available but DISARMED. Press M to arm; press P to disarm.")
        else:
            print("Mouse control disabled. Restart with --enable-mouse to allow moves.")
    elif bootstrap_start:
        print("Waiting for board detection; the starting-position profile will be created and loaded automatically.")
    else:
        print("Recognition disabled. Create samples with: python -m rooki.calibrate --image data\\rooki-window-capture.png --left X --top Y --size N")
    print("Keep the browser restored (not minimized).")

    try:
        control = capture.start_free_threaded()
        delay_ms = max(1, round(1000 / fps))
        last_panel_update = 0.0
        while True:
            if voice_listen:
                while not voice_commands.empty():
                    voice_command = voice_commands.get()
                    if voice_command.name == "pause":
                        auto_paused = True
                        selector.mouse_armed = False
                        selector.message = "Paused by voice command"
                        announce("Okay, pausing. Say resume when you're ready.")
                    elif voice_command.name == "resume":
                        if game_started and not board_tracker.desynchronized and expected_position_key is None:
                            auto_paused = False
                            selector.message = "Resumed by voice command"
                            announce("We're back. Let's play!")
                        else:
                            announce("I can't resume until the board is verified and the game is started.")
                    elif voice_command.name == "status":
                        turn_name = "White" if current_board is None or current_board.turn == chess.WHITE else "Black"
                        announce(f"I'm {('paused' if auto_paused else 'active')}. The board is "
                                 f"{'verified' if current_board is not None else 'not verified yet'}, "
                                 f"and it's {turn_name}'s turn.")
                    elif voice_command.name == "help":
                        announce("You can say pause, resume, status, or say I am white or I am black.")
                    elif voice_command.name == "set_color" and voice_command.value:
                        play_as = voice_command.value
                        selector.message = f"Rooki seat changed to {play_as}"
                        announce(f"Got it. I'll play {play_as}.")
            if controls is not None:
                stop_requested = False
                for command in controls.drain_commands():
                    if command == "start":
                        if not auto_play:
                            selector.message = "Start Game requires --auto-play; manual mode remains available"
                        elif current_board is None or selector.region is None or board_tracker.desynchronized:
                            selector.message = "Not ready: waiting for a confidently recognized, stable board"
                        else:
                            game_started = True
                            auto_paused = False
                            selector.mouse_armed = False
                            selector.message = f"GAME STARTED - Rooki is playing as {play_as}"
                            announce(personality.game_start())
                    elif command == "stop":
                        selector.message = "Stopped from floating controls"
                        stop_requested = True
                        break
                    if command == "pause":
                        selector.mouse_armed = False
                        selector.requested_move = None
                        auto_paused = True
                        selector.message = "PAUSED from floating controls"
                    elif command == "resume":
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

            if (expected_position_key is not None
                    and time.monotonic() > expected_verify_after + 5.0):
                selector.mouse_armed = False
                auto_paused = True
                expected_position_key = None
                selector.message = "MOVE VERIFICATION TIMED OUT - controls paused; inspect board and press T to re-sync"
            if frame is not None and watchdog.stale() and (enable_mouse or auto_play):
                if selector.mouse_armed or not auto_paused:
                    selector.mouse_armed = False
                    auto_paused = True
                    selector.message = "STALE SCREEN CAPTURE - controls paused; press U after recovery"
            if frame is None:
                waiting = np.zeros((480, 800, 3), dtype=np.uint8)
                cv2.putText(waiting, "Waiting for browser window frames...",
                            (30, 235), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                            (230, 230, 230), 2, cv2.LINE_AA)
                if preview_visible:
                    cv2.imshow(WINDOW_NAME, waiting)
            else:
                if (auto_detect and selector.region is None
                        and time.monotonic() - last_board_detection >= 1.0):
                    detection = detect_board_region(frame)
                    last_board_detection = time.monotonic()
                    if detection is not None:
                        selector.region = detection.region
                        selector.message = (
                            f"Board auto-detected ({detection.confidence:.0%} confidence); "
                            "drag to adjust if needed"
                        )
                        print(
                            f"Board auto-detected at {detection.region.left},"
                            f"{detection.region.top} size "
                            f"{detection.region.width}x{detection.region.height} "
                            f"(confidence {detection.confidence:.0%})."
                        )
                if bootstrap_start and recognizer is None and selector.region is not None:
                    mapped_crops = list(crop_squares(frame, selector.region, orientation))
                    try:
                        recognizer = create_start_position_profile(
                            mapped_crops, Path("data/piece_samples_autostart.json")
                        )
                        recognizer.validate_complete()
                        selector.message = (
                            "Theme bootstrapped from the standard starting position; "
                            "checking recognition confidence"
                        )
                        print(
                            "Created data/piece_samples_autostart.json from the visible "
                            "standard starting position. Keep this board theme for future sessions."
                        )
                    except (OSError, ValueError) as exc:
                        bootstrap_start = False
                        selector.message = f"Auto-bootstrap failed safely: {exc}"
                        print(selector.message)
                if recognizer is not None and selector.region is not None and time.monotonic() - last_recognition >= 0.5:
                    try:
                        mapped = list(crop_squares(frame, selector.region, orientation))
                        latest_predictions = recognize_board(mapped, recognizer)
                        uncertain = [sq for sq, pred in latest_predictions.items() if not pred.accepted]
                        if uncertain:
                            details = []
                            for square in uncertain[:8]:
                                prediction = latest_predictions[square]
                                nearest = ", ".join(
                                    f"{label}:{distance:.2f}"
                                    for label, distance in prediction.alternatives[:2]
                                )
                                details.append(f"{square} [{nearest or 'no class match'}]")
                            raise ValueError(
                                "Low-confidence squares (best/runner-up distance): "
                                + "; ".join(details)
                            )
                        symbols = {sq: pred.label for sq, pred in latest_predictions.items()}
                        board = board_from_recognition(symbols, turn=turn)
                        previous_trusted = board_tracker.board
                        stable_board = board_tracker.observe(board)
                        if (game_started and previous_trusted is not None
                                and stable_board is not None
                                and previous_trusted.board_fen() != stable_board.board_fen()
                                and stable_board.move_stack):
                            last_move = stable_board.peek()
                            bot_color = color_for_seat(play_as, orientation)
                            if previous_trusted.turn != bot_color:
                                detected_san = previous_trusted.san(last_move)
                                if controls is not None:
                                    controls.set_live_data(
                                        detected=detected_san,
                                        history=_format_move_history(stable_board),
                                    )
                                announce(personality.opponent_move(detected_san))
                        current_board = stable_board
                        if stable_board is None:
                            selector.mouse_armed = False
                            legal_targets = []
                            selector.legal_targets = []
                            if board_tracker.desynchronized:
                                selector.mouse_armed = False
                                auto_paused = True
                                position_message = f"BOARD OUT OF SYNC - {board_tracker.last_error}"
                            else:
                                position_message = "Checking board stability - waiting for a second matching frame"
                        else:
                            if not checkpoint_checked:
                                checkpoint_checked = True
                                if (restored_checkpoint is not None
                                        and restored_checkpoint.board.board_fen() == stable_board.board_fen()
                                        and restored_checkpoint.board.turn == (
                                            chess.WHITE if turn == "white"
                                            else chess.BLACK
                                        )
                                        and restored_checkpoint.metadata.get("window_title") == selected_title):
                                    board_tracker.restore(restored_checkpoint.board)
                                    stable_board = board_tracker.board
                                    current_board = stable_board
                                    last_checkpoint_key = position_key(stable_board)
                                    selector.message = "RESTORED last verified session history from local checkpoint"
                                    print("Restored matching session history, side to move and castling rights.")
                                elif restored_checkpoint is not None:
                                    print(
                                        "Saved checkpoint does not match the visible board, requested turn, "
                                        "or selected window; starting a fresh tracked position."
                                    )
                            turn = "white" if stable_board.turn == chess.WHITE else "black"
                            if checkpoint_path is not None:
                                key = position_key(stable_board)
                                if key != last_checkpoint_key:
                                    try:
                                        SessionCheckpoint.save(
                                            checkpoint_path, stable_board,
                                            {"window_title": selected_title,
                                             "orientation": orientation,
                                             "mode": "screen-practice"},
                                        )
                                        last_checkpoint_key = key
                                    except OSError as exc:
                                        selector.message = f"Checkpoint save failed: {exc}"
                            legal_targets = legal_destinations(stable_board, selector.selected_square) if selector.selected_square else []
                            selector.legal_targets = legal_targets
                            if controls is not None:
                                side_to_move = "White" if stable_board.turn == chess.WHITE else "Black"
                                controls.set_live_data(
                                    board=f"Verified • {side_to_move} to move • 64/64 squares accepted"
                                )
                            if expected_position_key is not None and time.monotonic() >= expected_verify_after:
                                if position_key(stable_board) == expected_position_key:
                                    position_message = "MOVE VERIFIED - stable board matches expected position"
                                    selector.message = position_message
                                    expected_position_key = None
                                else:
                                    position_message = "MOVE NOT VERIFIED - stable board differs; mouse disarmed"
                                    selector.message = position_message
                                    selector.mouse_armed = False
                                    if auto_play:
                                        auto_paused = True
                                    expected_position_key = None
                            else:
                                position_message = f"Stable position | {len(symbols)} confident squares"
                    except ValueError as exc:
                        # Discard a noisy frame without erasing the last trusted position.
                        board_tracker.reject_candidate()
                        current_board = None
                        legal_targets = []
                        selector.legal_targets = []
                        position_message = f"Position uncertain: {exc}"
                    last_recognition = time.monotonic()

                # Autonomous screen player: decisions use only the locally recognized board.
                if (auto_play and game_started and not auto_paused and expected_position_key is None
                        and current_board is not None and selector.region is not None
                        and not current_board.is_game_over()):
                    try:
                        bot_color = color_for_seat(play_as, orientation)
                        if current_board.turn == bot_color:
                            plan, decision = plan_screen_move(
                                current_board, seat=play_as, orientation=orientation
                            )
                            if not decision.allowed:
                                raise ValueError(decision.reason)
                            if mouse_controller is None:
                                from .mouse_control import WindowMouseController
                                mouse_controller = WindowMouseController(
                                    hwnd, frame.shape[1], frame.shape[0]
                                )
                            move = mouse_controller.execute_uci(
                                current_board, plan.uci, selector.region, orientation
                            )
                            announce(personality.own_move(current_board, move))
                            expected = current_board.copy()
                            expected.push(move)
                            if controls is not None:
                                controls.set_live_data(
                                    rooki=plan.san,
                                    history=_format_move_history(expected),
                                )
                            expected_position_key = position_key(expected)
                            expected_verify_after = time.monotonic() + 1.25
                            current_board = None
                            latest_predictions = None
                            legal_targets = []
                            selector.legal_targets = []
                            selector.selected_square = None
                            selector.mouse_armed = False
                            last_recognition = 0.0
                            selector.message = f"ROOKI PLAYED {plan.san}; verifying the board..."
                    except Exception as exc:
                        auto_paused = True
                        selector.mouse_armed = False
                        selector.message = f"AUTO-PLAY PAUSED: {exc}"

                if selector.requested_move is not None:
                    source, destination = selector.requested_move
                    selector.requested_move = None
                    if not enable_mouse:
                        selector.message = "Mouse control is disabled; restart with --enable-mouse"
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
                            move = mouse_controller.execute_uci(
                                current_board, uci, selector.region, orientation
                            )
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
                    cv2.imshow(WINDOW_NAME, _draw_overlay(frame, selector, orientation,
                                                         latest_predictions, legal_targets,
                                                         position_message))

            if controls is not None and time.monotonic() - last_panel_update >= 0.5:
                ready_to_start = bool(
                    auto_play and not game_started and current_board is not None
                    and selector.region is not None and not board_tracker.desynchronized
                )
                controls.set_ready(ready_to_start)
                if ready_to_start:
                    panel_status = "Board verified • ready to start"
                else:
                    panel_status = position_message if recognizer is not None else selector.message
                if selector.selected_square and legal_targets:
                    panel_status = "Legal from " + selector.selected_square + ": " + ", ".join(legal_targets)
                if auto_paused:
                    panel_status = "Paused • " + panel_status
                controls.set_status(panel_status)
                board_display = position_message
                if current_board is not None:
                    side_to_move = "White" if current_board.turn == chess.WHITE else "Black"
                    board_display = f"Verified • {side_to_move} to move • 64/64 squares accepted"
                controls.set_live_data(
                    board=board_display,
                    voice=voice_state["status"],
                )
                last_panel_update = time.monotonic()

            key = cv2.waitKey(delay_ms if preview_visible else 1) & 0xFF
            if key in (ord("q"), 27):
                break
            if key == ord("o"):
                orientation = ("black-bottom" if orientation == "white-bottom"
                               else "white-bottom")
                selector.orientation = orientation
                selector.selected_square = None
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
                    selector.message = "MOUSE ARMED - click a legal destination" if selector.mouse_armed else "Mouse disarmed"
            elif key == ord("p"):
                selector.mouse_armed = False
                selector.requested_move = None
                auto_paused = True
                selector.message = "PAUSED - auto-play and mouse disarmed"
            elif key == ord("u") and auto_play:
                if board_tracker.desynchronized or expected_position_key is not None:
                    selector.message = "Cannot resume: resolve board sync / move verification first"
                else:
                    auto_paused = False
                    selector.message = "AUTO-PLAY RESUMED"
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
        if voice_listen:
            voice_stop.set()
            if voice_thread is not None:
                voice_thread.join(timeout=2)
        if speech is not None:
            speech.close()
        if control is not None:
            control.stop()
            control.wait()
        if controls is not None:
            controls.stop()
        cv2.destroyAllWindows()

    closed_by_capture = capture_closed.is_set()
    if selector.region:
        r = selector.region
        print(f"Selected board (window-relative): left={r.left}, top={r.top}, "
              f"width={r.width}, height={r.height}")
        print("Window capture, board recognition, legal moves, and guarded mouse control are ready.")
    else:
        print("No board region selected.")
    return closed_by_capture


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Rooki v1.2.2 screen-first autonomous chess streamer"
    )
    parser.add_argument("--fps", type=int, default=12, help="Preview rate, 1-60 (default: 12)")
    parser.add_argument("--window-title", help="Select a visible window by title substring")
    parser.add_argument("--screenshot", type=Path,
                        help="Path used when you press S to save the current browser frame.")
    parser.add_argument("--samples", type=Path, action="append", help="Calibration JSON profile; repeat to combine multiple chess themes.")
    parser.add_argument("--turn", choices=("white", "black"), default="white",
                        help="Side to move in the visible position.")
    parser.add_argument("--enable-mouse", action="store_true",
                        help="Enable guarded manual mouse moves (still disarmed until M is pressed).")
    parser.add_argument("--auto-play", action="store_true",
                        help="Automatically play the assigned side on a stable, calibrated practice board.")
    parser.add_argument("--no-checkpoint", action="store_true",
                        help="Disable crash-recovery checkpoint writes.")
    parser.add_argument("--checkpoint", type=Path, default=Path("data/rooki_session.json"),
                        help="Path for the local session checkpoint.")
    parser.add_argument("--reconnect", action="store_true",
                        help="Reconnect capture after the selected window closes or capture errors occur.")
    parser.add_argument("--no-auto-detect", action="store_true",
                        help="Disable automatic board localization and select the board manually.")
    parser.add_argument("--floating-controls", action="store_true",
                        help="Show a compact always-on-top Rooki control panel.")
    parser.add_argument("--hide-preview", action="store_true",
                        help="Start with the large preview hidden (requires --floating-controls).")
    parser.add_argument("--orientation", choices=("white-bottom", "black-bottom"),
                        default="white-bottom", help="Orientation of the visible board.")
    parser.add_argument("--bootstrap-start", action="store_true",
                        help="Create a theme profile automatically ONLY when the board is at the standard initial position.")
    parser.add_argument("--voice", action="store_true",
                        help='Enable local spoken dialogue (install with: pip install -e ".[voice]").')
    parser.add_argument("--voice-listen", action="store_true",
                        help="Enable local wake-word / F2 voice commands using Vosk.")
    parser.add_argument("--voice-model", type=Path, default=Path("data/vosk-model-small-en-us-0.15"),
                        help="Extracted Vosk English model directory.")
    parser.add_argument("--play-as", choices=("top", "bottom", "white", "black"), default="top",
                        help="Rooki's seat/color; top is the default because the human is usually bottom.")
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
