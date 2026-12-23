"""Built-in interactive local practice chessboard and synthetic board renderer.

Provides:
1. `render_practice_board_image(...)`: deterministic OpenCV renderer with 4
   board themes and crisp distinct vector piece silhouettes — ideal for vision
   testing, multi-theme dataset generation, and regression verification.
2. `PracticeBoardApp`: full interactive Tkinter chessboard where you can either
   play directly against Rooki immediately (zero calibration required, with
   Stockfish/Strategy, voice, personality, eval bar, opening recognition, OBS
   overlay, and post-game review) OR run in "Vision Target" mode as a 100%
   permitted local chessboard for calibrating and testing Rooki's screen vision
   and guarded mouse control!
"""
from __future__ import annotations

import argparse
import base64
from dataclasses import dataclass
from pathlib import Path
import random
import threading
import time
from typing import Iterable

import chess
import chess.pgn
import cv2
import numpy as np

from .avatar_assets import load_avatar_sprites, resize_rgba_premultiplied, sprite_key_for_emotion
from .avatar_director import AvatarDirector
from .board_geometry import BoardRegion, chess_square_to_screen, screen_square_to_chess
from .chat_poll import MoveVotePoll
from .chat_responder import LiveGameContext, StreamChatResponder
from .chess_understanding import analyze_position_facts, detect_opening
from .commentary_scheduler import CommentaryScheduler
from .core.event_bus import EventBus, EventKind, EventPriority, RookiEvent
from .highlights import HighlightLogger
from .llm_commentary import CommentaryPlanner, HttpLLMProvider
from .memory import RookiMemory
from .move_selector import DifficultyLevel, MoveSelector, PlayingStyle
from .personality import RookiPersonality
from .personality_profiles import ProfileManager
from .puzzles import PuzzleSession
from .review import review_game_detailed
from .safety.emergency_stop import EmergencyStopController
from .settings import RookiSettings
from .sound_fx import ChessSoundEffects
from .stockfish_engine import StockfishEngine
from .stream_chat import ChatMessage, StreamChatManager
from .stream_director import StreamDirector
from .stream_overlay import OverlayState, create_overlay_server
from .theme import (
    AnimatedAvatarCanvas,
    RookiPalette,
    apply_rooki_ttk_style,
    apply_rooki_window_icon,
    bind_button_hover,
    make_checkered_bar,
)


@dataclass(frozen=True)
class BoardTheme:
    name: str
    light_rgb: tuple[int, int, int]
    dark_rgb: tuple[int, int, int]
    highlight_rgb: tuple[int, int, int]
    select_rgb: tuple[int, int, int]
    check_rgb: tuple[int, int, int]
    white_piece_rgb: tuple[int, int, int]
    white_outline_rgb: tuple[int, int, int]
    black_piece_rgb: tuple[int, int, int]
    black_outline_rgb: tuple[int, int, int]


THEMES: dict[str, BoardTheme] = {
    "rooki_plum": BoardTheme(
        name="Rooki Royal Plum",
        light_rgb=(239, 233, 250),
        dark_rgb=(112, 80, 164),
        highlight_rgb=(246, 201, 69),
        select_rgb=(192, 132, 252),
        check_rgb=(244, 63, 94),
        white_piece_rgb=(252, 250, 255),
        white_outline_rgb=(36, 22, 60),
        black_piece_rgb=(32, 22, 48),
        black_outline_rgb=(228, 214, 248),
    ),
    "classic": BoardTheme(
        name="Classic Green",
        light_rgb=(238, 238, 210),
        dark_rgb=(118, 150, 86),
        highlight_rgb=(246, 246, 105),
        select_rgb=(186, 202, 68),
        check_rgb=(235, 97, 80),
        white_piece_rgb=(250, 250, 248),
        white_outline_rgb=(35, 35, 35),
        black_piece_rgb=(38, 40, 44),
        black_outline_rgb=(220, 224, 230),
    ),
    "wood": BoardTheme(
        name="Tournament Wood",
        light_rgb=(240, 217, 181),
        dark_rgb=(181, 136, 99),
        highlight_rgb=(205, 210, 106),
        select_rgb=(170, 162, 58),
        check_rgb=(220, 78, 65),
        white_piece_rgb=(252, 248, 238),
        white_outline_rgb=(42, 30, 22),
        black_piece_rgb=(46, 36, 30),
        black_outline_rgb=(224, 212, 198),
    ),
    "ocean": BoardTheme(
        name="Ocean Slate",
        light_rgb=(222, 232, 242),
        dark_rgb=(114, 146, 178),
        highlight_rgb=(162, 214, 245),
        select_rgb=(118, 190, 230),
        check_rgb=(230, 88, 92),
        white_piece_rgb=(252, 253, 255),
        white_outline_rgb=(28, 38, 52),
        black_piece_rgb=(30, 38, 50),
        black_outline_rgb=(210, 222, 236),
    ),
    "midnight": BoardTheme(
        name="Rooki Midnight",
        light_rgb=(226, 220, 240),
        dark_rgb=(122, 102, 166),
        highlight_rgb=(195, 168, 245),
        select_rgb=(162, 130, 232),
        check_rgb=(238, 86, 118),
        white_piece_rgb=(252, 250, 255),
        white_outline_rgb=(32, 24, 48),
        black_piece_rgb=(34, 28, 46),
        black_outline_rgb=(218, 206, 242),
    ),
    "lichess_wood": BoardTheme(
        name="Lichess Brown",
        light_rgb=(240, 217, 181),
        dark_rgb=(181, 136, 99),
        highlight_rgb=(205, 210, 106),
        select_rgb=(130, 151, 105),
        check_rgb=(232, 74, 68),
        white_piece_rgb=(255, 255, 255),
        white_outline_rgb=(20, 20, 20),
        black_piece_rgb=(26, 26, 28),
        black_outline_rgb=(235, 235, 235),
    ),
}


_PIECE_VALUE = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
}
_PIECE_UNICODE = {
    (chess.WHITE, chess.QUEEN): "♕",
    (chess.WHITE, chess.ROOK): "♖",
    (chess.WHITE, chess.BISHOP): "♗",
    (chess.WHITE, chess.KNIGHT): "♘",
    (chess.WHITE, chess.PAWN): "♙",
    (chess.BLACK, chess.QUEEN): "♛",
    (chess.BLACK, chess.ROOK): "♜",
    (chess.BLACK, chess.BISHOP): "♝",
    (chess.BLACK, chess.KNIGHT): "♞",
    (chess.BLACK, chess.PAWN): "♟",
}


def compute_captured_material(board: chess.Board) -> tuple[str, str, int]:
    """Return `(captured_by_white, captured_by_black, white_minus_black_pawns)`."""
    start_counts = {
        chess.QUEEN: 1,
        chess.ROOK: 2,
        chess.BISHOP: 2,
        chess.KNIGHT: 2,
        chess.PAWN: 8,
    }
    white_captured: list[str] = []
    black_captured: list[str] = []
    white_mat = 0
    black_mat = 0
    for pt in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN):
        w_have = len(board.pieces(pt, chess.WHITE))
        b_have = len(board.pieces(pt, chess.BLACK))
        white_mat += w_have * _PIECE_VALUE[pt]
        black_mat += b_have * _PIECE_VALUE[pt]
        missing_black = max(0, start_counts[pt] - b_have)
        missing_white = max(0, start_counts[pt] - w_have)
        white_captured.extend([_PIECE_UNICODE[(chess.BLACK, pt)]] * missing_black)
        black_captured.extend([_PIECE_UNICODE[(chess.WHITE, pt)]] * missing_white)
    return "".join(white_captured), "".join(black_captured), white_mat - black_mat


def _build_smooth_piece_sprites(
    theme: BoardTheme, cell_size: int, tk_mod, *, supersample: int = 2
) -> dict[tuple[bool, int], object]:
    """Render anti-aliased transparent piece sprites (1x crisp on Potato PCs, 2x-3x supersampled otherwise)."""
    ss = max(1, min(3, int(supersample)))
    hi = cell_size * ss
    sprites: dict[tuple[bool, int], object] = {}
    for color in (chess.WHITE, chess.BLACK):
        fill_bgr = _rgb_to_bgr(theme.white_piece_rgb if color == chess.WHITE else theme.black_piece_rgb)
        out_bgr = _rgb_to_bgr(theme.white_outline_rgb if color == chess.WHITE else theme.black_outline_rgb)
        for pt in (chess.PAWN, chess.ROOK, chess.KNIGHT, chess.BISHOP, chess.QUEEN, chess.KING):
            polys, circles = _piece_polygons_norm(pt)
            canvas_bgra = np.zeros((hi, hi, 4), dtype=np.uint8)
            shadow = np.zeros((hi, hi, 4), dtype=np.uint8)
            thick = max(3, hi // 28)
            off_x, off_y = max(2, ss * 2), max(3, ss * 3)
            # Soft drop shadow
            for poly in polys:
                spts = np.array(
                    [[round(px * hi) + off_x, round(py * hi) + off_y] for px, py in poly],
                    dtype=np.int32,
                )
                cv2.fillPoly(shadow, [spts], (0, 0, 0, 110), cv2.LINE_AA)
            for cx, cy, r in circles:
                cv2.circle(
                    shadow,
                    (round(cx * hi) + off_x, round(cy * hi) + off_y),
                    max(4, round(r * hi)),
                    (0, 0, 0, 110),
                    -1,
                    cv2.LINE_AA,
                )
            shadow = cv2.GaussianBlur(shadow, (0, 0), sigmaX=ss * 1.4, sigmaY=ss * 1.4)
            canvas_bgra = shadow

            # Crisp vector piece body + outline
            fill_bgra = (fill_bgr[0], fill_bgr[1], fill_bgr[2], 255)
            out_bgra = (out_bgr[0], out_bgr[1], out_bgr[2], 255)
            for poly in polys:
                pts = np.array([[round(px * hi), round(py * hi)] for px, py in poly], dtype=np.int32)
                cv2.fillPoly(canvas_bgra, [pts], fill_bgra, cv2.LINE_AA)
                cv2.polylines(canvas_bgra, [pts], True, out_bgra, thick, cv2.LINE_AA)
            for cx, cy, r in circles:
                center = (round(cx * hi), round(cy * hi))
                rad = max(4, round(r * hi))
                cv2.circle(canvas_bgra, center, rad, fill_bgra, -1, cv2.LINE_AA)
                cv2.circle(canvas_bgra, center, rad, out_bgra, thick, cv2.LINE_AA)

            small = resize_rgba_premultiplied(canvas_bgra, cell_size)
            ok, buf = cv2.imencode(".png", small)
            if ok:
                b64 = base64.b64encode(buf.tobytes()).decode("ascii")
                sprites[(color, pt)] = tk_mod.PhotoImage(data=b64)
    return sprites


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _rgb_to_bgr(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    return (rgb[2], rgb[1], rgb[0])


def _piece_polygons_norm(piece_type: int) -> tuple[list[list[tuple[float, float]]], list[tuple[float, float, float]]]:
    """Return normalized (0..1) polygons and (cx, cy, r) circles defining crisp piece silhouettes."""
    if piece_type == chess.PAWN:
        polys = [
            [(0.28, 0.84), (0.72, 0.84), (0.68, 0.74), (0.32, 0.74)],
            [(0.37, 0.74), (0.63, 0.74), (0.57, 0.48), (0.43, 0.48)],
        ]
        circles = [(0.50, 0.34, 0.145)]
    elif piece_type == chess.ROOK:
        polys = [
            [(0.22, 0.85), (0.78, 0.85), (0.74, 0.74), (0.26, 0.74)],
            [(0.31, 0.74), (0.69, 0.74), (0.66, 0.38), (0.34, 0.38)],
            # Distinctive crenellated battlements
            [
                (0.24, 0.38), (0.76, 0.38), (0.76, 0.18), (0.64, 0.18),
                (0.64, 0.27), (0.56, 0.27), (0.56, 0.18), (0.44, 0.18),
                (0.44, 0.27), (0.36, 0.27), (0.36, 0.18), (0.24, 0.18),
            ],
        ]
        circles = []
    elif piece_type == chess.KNIGHT:
        polys = [
            [(0.22, 0.85), (0.78, 0.85), (0.74, 0.74), (0.26, 0.74)],
            # Distinctive asymmetric horse head & mane
            [
                (0.30, 0.74), (0.70, 0.74), (0.68, 0.44), (0.62, 0.24),
                (0.47, 0.16), (0.39, 0.24), (0.21, 0.42), (0.28, 0.50),
                (0.43, 0.45), (0.36, 0.60),
            ],
        ]
        circles = []
    elif piece_type == chess.BISHOP:
        polys = [
            [(0.22, 0.85), (0.78, 0.85), (0.72, 0.75), (0.28, 0.75)],
            [(0.35, 0.75), (0.65, 0.75), (0.59, 0.54), (0.41, 0.54)],
            # Pointed bishop miter
            [(0.50, 0.18), (0.66, 0.42), (0.59, 0.56), (0.41, 0.56), (0.34, 0.42)],
        ]
        circles = [(0.50, 0.15, 0.06)]
    elif piece_type == chess.QUEEN:
        polys = [
            [(0.20, 0.85), (0.80, 0.85), (0.75, 0.75), (0.25, 0.75)],
            # 5-point crown silhouette
            [
                (0.28, 0.75), (0.72, 0.75), (0.82, 0.28), (0.65, 0.52),
                (0.60, 0.22), (0.50, 0.48), (0.40, 0.22), (0.35, 0.52),
                (0.18, 0.28),
            ],
        ]
        circles = [(0.18, 0.25, 0.045), (0.40, 0.19, 0.045), (0.60, 0.19, 0.045), (0.82, 0.25, 0.045)]
    else:  # KING
        polys = [
            [(0.20, 0.85), (0.80, 0.85), (0.75, 0.75), (0.25, 0.75)],
            # Broad regal crown + prominent top cross
            [(0.29, 0.75), (0.71, 0.75), (0.76, 0.42), (0.62, 0.34), (0.38, 0.34), (0.24, 0.42)],
            [(0.45, 0.34), (0.55, 0.34), (0.55, 0.10), (0.45, 0.10)],
            [(0.36, 0.23), (0.64, 0.23), (0.64, 0.16), (0.36, 0.16)],
        ]
        circles = []
    return polys, circles


def render_practice_board_image(
    board: chess.Board,
    *,
    size: int = 640,
    orientation: str = "white-bottom",
    theme_name: str = "classic",
    margin: int = 0,
    last_move: chess.Move | None = None,
    legal_dots: Iterable[str] = (),
    draw_coordinates: bool = True,
) -> tuple[np.ndarray, BoardRegion]:
    """Render a crisp BGR image of `board` and return `(frame, board_region)`.

    Used both for synthetic vision regression tests and multi-theme evaluation.
    """
    theme = THEMES.get(theme_name, THEMES["classic"])
    total = size + 2 * margin
    frame = np.full((total, total, 3), (28, 32, 38), dtype=np.uint8)
    region = BoardRegion(margin, margin, size, size)

    highlight_squares: set[str] = set()
    if last_move is not None:
        highlight_squares.add(chess.square_name(last_move.from_square))
        highlight_squares.add(chess.square_name(last_move.to_square))
    dot_squares = set(legal_dots)

    checked_sq: str | None = None
    if board.is_check():
        king_sq = board.king(board.turn)
        if king_sq is not None:
            checked_sq = chess.square_name(king_sq)

    for row in range(8):
        for col in range(8):
            sq_name = screen_square_to_chess(col, row, orientation)
            sq_idx = chess.parse_square(sq_name)
            x0, y0, x1, y1 = region.square_rect(col, row)
            is_light = (chess.square_file(sq_idx) + chess.square_rank(sq_idx)) % 2 == 1
            rgb = theme.light_rgb if is_light else theme.dark_rgb
            if sq_name in highlight_squares:
                rgb = theme.highlight_rgb
            if sq_name == checked_sq:
                rgb = theme.check_rgb
            cv2.rectangle(frame, (x0, y0), (x1 - 1, y1 - 1), _rgb_to_bgr(rgb), -1)

            if draw_coordinates:
                coord_color = _rgb_to_bgr(theme.dark_rgb if is_light else theme.light_rgb)
                if col == 0:
                    cv2.putText(
                        frame, sq_name[1], (x0 + 3, y0 + max(12, (y1 - y0) // 5)),
                        cv2.FONT_HERSHEY_SIMPLEX, max(0.32, (y1 - y0) / 210.0),
                        coord_color, 1, cv2.LINE_AA,
                    )
                if row == 7:
                    cv2.putText(
                        frame, sq_name[0], (x1 - max(12, (x1 - x0) // 5), y1 - 4),
                        cv2.FONT_HERSHEY_SIMPLEX, max(0.32, (x1 - x0) / 210.0),
                        coord_color, 1, cv2.LINE_AA,
                    )

            piece = board.piece_at(sq_idx)
            if piece is not None:
                cell_w, cell_h = x1 - x0, y1 - y0
                fill = _rgb_to_bgr(
                    theme.white_piece_rgb if piece.color == chess.WHITE else theme.black_piece_rgb
                )
                outline = _rgb_to_bgr(
                    theme.white_outline_rgb if piece.color == chess.WHITE else theme.black_outline_rgb
                )
                polys, circles = _piece_polygons_norm(piece.piece_type)
                thickness = max(1, cell_w // 32)
                for poly in polys:
                    pts = np.array(
                        [[x0 + round(px * cell_w), y0 + round(py * cell_h)] for px, py in poly],
                        dtype=np.int32,
                    )
                    cv2.fillPoly(frame, [pts], fill, cv2.LINE_AA)
                    cv2.polylines(frame, [pts], True, outline, thickness, cv2.LINE_AA)
                for cx, cy, r in circles:
                    center = (x0 + round(cx * cell_w), y0 + round(cy * cell_h))
                    radius = max(2, round(r * min(cell_w, cell_h)))
                    cv2.circle(frame, center, radius, fill, -1, cv2.LINE_AA)
                    cv2.circle(frame, center, radius, outline, thickness, cv2.LINE_AA)
            elif sq_name in dot_squares:
                cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
                radius = max(4, min(x1 - x0, y1 - y0) // 9)
                cv2.circle(frame, (cx, cy), radius, (70, 85, 75), -1, cv2.LINE_AA)

    return frame, region


TIME_CONTROLS: dict[str, tuple[int, int]] = {
    "unlimited": (0, 0),
    "3+2": (180, 2),
    "5+0": (300, 0),
    "10+0": (600, 0),
    "15+10": (900, 10),
}


def format_clock(seconds: float) -> str:
    """Format remaining chess clock seconds cleanly as MM:SS (or SS.d under 10s)."""
    sec = max(0.0, float(seconds))
    if sec < 10.0:
        return f"0:{sec:04.1f}"
    total = int(sec)
    mins, rem = divmod(total, 60)
    return f"{mins}:{rem:02d}"


class PracticeBoardApp:
    """Interactive Tkinter practice chessboard for direct play vs Rooki or vision calibration."""

    def __init__(
        self,
        *,
        settings: RookiSettings | None = None,
        vision_target_only: bool = False,
        solo_mode: bool = False,
        force_stream: bool = False,
        start_puzzles: bool = False,
    ) -> None:
        self.settings = settings or RookiSettings.load()
        self.vision_target_only = vision_target_only
        self.solo_mode = solo_mode
        self.force_stream = force_stream
        self.start_puzzles = start_puzzles
        self.board = chess.Board()
        self.puzzle_session = PuzzleSession()
        self.move_poll = MoveVotePoll(duration_seconds=25.0)
        self.replay_ply: int | None = None  # None = viewing live position; int = scrubbing history
        self.orientation = self.settings.orientation
        self.theme_name = self.settings.practice_board_theme if self.settings.practice_board_theme in THEMES else "rooki_plum"
        self.human_color = chess.WHITE if self.orientation == "white-bottom" else chess.BLACK
        self.selected_square: str | None = None
        self.legal_targets: list[str] = []
        self.paused = False
        self.thinking = False
        self.emergency_stop = EmergencyStopController()
        self.event_bus = EventBus()
        self.commentary_scheduler = CommentaryScheduler()
        self.memory = RookiMemory()
        self.personality = RookiPersonality(
            memory=self.memory,
            commentary_style=self.settings.commentary_style,
        )
        self.avatar_director = AvatarDirector(
            overlay_state=None,
            low_effects=self.settings.low_effects_mode,
            reduced_motion=self.settings.reduced_motion,
            max_particles=self.settings.max_particles,
        )
        self.avatar_director.attach(self.event_bus)
        self.highlights = HighlightLogger()
        self.highlights.attach(self.event_bus)
        self.profile_manager = ProfileManager(
            initial_profile=self.settings.personality_profile,
            default_evil_duration_seconds=self.settings.evil_mode_duration_seconds,
            teasing_intensity=self.settings.teasing_intensity,
            event_bus=self.event_bus,
            personality=self.personality,
        )
        self.stream_director = StreamDirector(
            enabled=(self.settings.stream_director_enabled and not self.vision_target_only),
            minimum_idle_seconds=self.settings.stream_director_min_idle_seconds,
            ambient_cooldown_seconds=self.settings.stream_director_ambient_cooldown_seconds,
            quiet_mode=self.settings.stream_director_quiet_mode,
            max_ambient_lines_per_10_minutes=self.settings.stream_director_max_ambient_per_10m,
            scheduler=self.commentary_scheduler,
            event_bus=self.event_bus,
        )
        llm_prov = (
            HttpLLMProvider(
                provider=self.settings.llm_provider,
                endpoint=(self.settings.llm_base_url.rstrip("/") + "/chat/completions"),
                model=self.settings.llm_model,
                timeout_seconds=self.settings.llm_timeout_seconds,
            )
            if self.settings.llm_enabled
            else None
        )
        self.commentary_planner = CommentaryPlanner(
            enabled=self.settings.llm_enabled,
            provider=llm_prov,
            offline_fallback=self.settings.llm_offline_fallback,
            timeout_seconds=self.settings.llm_timeout_seconds,
            max_output_chars=self.settings.llm_max_output_chars,
            max_concurrent_requests=self.settings.llm_max_concurrent_requests,
        )
        self.engine = StockfishEngine(
            self.settings.stockfish_path or None,
            threads=self.settings.stockfish_threads,
            hash_mb=self.settings.stockfish_hash_mb,
        )
        diff_key = (
            self.settings.difficulty
            if self.settings.difficulty in {d.value for d in DifficultyLevel}
            else "casual"
        )
        self.selector = MoveSelector(
            style=self.settings.playing_style,
            difficulty=diff_key,
            engine=self.engine if self.engine.is_available else None,
        )
        self.speech = None
        self.overlay_state: OverlayState | None = None
        self.overlay_server = None
        self.chat_manager: StreamChatManager | None = None
        self.last_eval_text = "Eval: ready"
        self.last_win_chance = 0.5
        self.last_explanation = "Make your first move or click 💡 Hint anytime!"
        self.last_commentary = self.personality.game_start()
        self._pending_promo: tuple[int, int] | None = None
        self._is_speaking = False
        self._lip_mouth = "closed"
        self._lip_rms = 0.0
        self.sfx = ChessSoundEffects(
            enabled=(self.settings.sfx_enabled and not self.vision_target_only),
            volume=0.72,
        )
        self.hint_move: chess.Move | None = None
        self._announced_opening = ""
        self.time_control = (
            self.settings.time_control
            if self.settings.time_control in TIME_CONTROLS
            else "unlimited"
        )
        base_sec, inc_sec = TIME_CONTROLS[self.time_control]
        self.white_time = float(base_sec)
        self.black_time = float(base_sec)
        self.time_increment = float(inc_sec)
        self._clock_last_tick = time.monotonic()
        self._flagged_winner: str | None = None

    def _init_optional_voice(self) -> None:
        if not self.settings.voice_enabled or self.vision_target_only:
            return
        try:
            from .voice import SpeechOutput

            def _on_speaking(active: bool) -> None:
                self._is_speaking = active
                if not active:
                    self._lip_mouth = "closed"
                    self._lip_rms = 0.0
                self.stream_director.update_state(tts_busy=active)
                if self.overlay_state is not None:
                    self.overlay_state.update(avatar_state="speaking" if active else "idle")

            def _on_lipsync(lip) -> None:
                self._lip_mouth = lip.mouth
                self._lip_rms = lip.rms
                if self.overlay_state is not None:
                    self.overlay_state.update(lip_rms=lip.rms, lip_mouth=lip.mouth)

            self.speech = SpeechOutput(
                rate=self.settings.tts_rate,
                volume=self.settings.tts_volume,
                voice=self.settings.tts_voice or None,
                pitch_semitones=self.settings.tts_pitch_semitones,
                on_speaking_changed=_on_speaking,
                on_lipsync_changed=_on_lipsync,
                lipsync_enabled=self.settings.audio_lipsync_enabled,
                lipsync_hz=self.settings.rms_publish_hz,
                event_bus=self.event_bus,
            )
            self.profile_manager.bind(speech=self.speech)
        except Exception:
            self.speech = None

    def _init_optional_overlay(self) -> None:
        want_overlay = self.force_stream or (self.settings.obs_overlay_enabled and not self.solo_mode)
        if not want_overlay or self.vision_target_only:
            return
        try:
            self.overlay_state = OverlayState()
            self.overlay_state.update(
                low_effects=self.settings.low_effects_mode,
                reduced_motion=self.settings.reduced_motion,
                potato_mode=self.settings.potato_mode,
                overlay_target_fps=self.settings.overlay_target_fps,
            )
            self.avatar_director._overlay = self.overlay_state
            self.profile_manager.bind(overlay_state=self.overlay_state)
            self.overlay_server = create_overlay_server(
                self.overlay_state, port=self.settings.obs_overlay_port
            )
            threading.Thread(
                target=self.overlay_server.serve_forever,
                name="rooki-practice-overlay",
                daemon=True,
            ).start()
        except Exception:
            self.overlay_state = None
            self.overlay_server = None

    def _publish_verified_move_events(
        self,
        before: chess.Board,
        move: chess.Move,
        after: chess.Board,
        *,
        by_rooki: bool,
        tactics: tuple[str, ...] = (),
    ) -> None:
        """Publish verified chess facts onto the EventBus for AvatarDirector & StreamDirector."""
        try:
            san = before.san(move)
            is_cap = before.is_capture(move)
            self.event_bus.publish(
                RookiEvent(
                    EventKind.MOVE_VERIFIED,
                    "practice_board",
                    payload={"san": san, "uci": move.uci(), "capture": is_cap, "verified": True, "by_rooki": by_rooki},
                )
            )
            if is_cap:
                self.event_bus.publish(
                    RookiEvent(EventKind.PIECE_CAPTURED, "practice_board", payload={"san": san, "verified": True})
                )
            if tactics and any(t in {"fork", "free_piece", "pin"} for t in tactics):
                self.event_bus.publish(
                    RookiEvent(
                        EventKind.TACTIC_DETECTED,
                        "practice_board",
                        payload={"verified": True, "brilliant": ("fork" in tactics), "tactics": list(tactics)},
                    )
                )
            if after.is_checkmate():
                self.event_bus.publish(
                    RookiEvent(
                        EventKind.CHECKMATE_DETECTED,
                        "practice_board",
                        priority=EventPriority.HIGH,
                        payload={"verified": True, "rooki_won": by_rooki, "san": san},
                    )
                )
            elif after.is_check():
                self.event_bus.publish(
                    RookiEvent(EventKind.CHECK_DETECTED, "practice_board", payload={"verified": True, "san": san})
                )
            facts = analyze_position_facts(after)
            side = "White" if after.turn == chess.WHITE else "Black"
            summary = f"{side} to move after {san} (material {facts.material_white_pawns:+d})."
            self.stream_director.update_state(
                context_revision=after.ply(),
                move_pending=False,
                game_uncertain=False,
                verified_position_summary=summary,
                profile=self.profile_manager.active_profile,
            )
        except Exception:
            pass

    def _speak(self, line: str) -> None:
        self.last_commentary = line
        if self.overlay_state is not None:
            opening = detect_opening(self.board)
            timed = self.time_control != "unlimited"
            prog = self.memory.progression_summary()
            lvl_txt = f"Lv.{prog['level']}" + (f" 🔥{prog['win_streak']}" if prog["win_streak"] >= 2 else "")
            last_uci = self.board.peek().uci() if self.board.move_stack else ""
            self.overlay_state.update(
                status="Paused" if self.paused else ("Thinking" if self.thinking else "Playing"),
                message=line,
                mood=self.personality.mood,
                emotion=self.personality.emotion.value,
                turn="White" if self.board.turn == chess.WHITE else "Black",
                opening=opening.name if opening else "",
                evaluation=self.last_eval_text,
                eval_white_pct=round(self.last_win_chance * 100),
                fen=self.board.fen(),
                last_move_uci=last_uci,
                orientation=self.orientation,
                level_badge=lvl_txt,
                white_clock=(format_clock(self.white_time) if timed else ""),
                black_clock=(format_clock(self.black_time) if timed else ""),
            )
        if self.speech is not None:
            try:
                self.speech.speak(line, self.personality.mood)
            except Exception:
                pass

    def run(self) -> None:
        import tkinter as tk
        from tkinter import messagebox, ttk

        self._init_optional_voice()
        self._init_optional_overlay()

        p = RookiPalette
        root = tk.Tk()
        title_mode = (
            "Vision Target"
            if self.vision_target_only
            else ("Stream Mode" if self.overlay_server is not None else "Solo Play")
        )
        root.title(f"Rooki.exe — {title_mode} Chessboard")
        root.configure(bg=p.BG_DARK)
        apply_rooki_window_icon(root, tk)
        apply_rooki_ttk_style(root, ttk)
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        win_w = min(1050, max(760, sw - 40))
        win_h = min(742, max(560, sh - 70))
        root.geometry(f"{win_w}x{win_h}")
        root.minsize(min(760, win_w), min(540, win_h))

        # Signature Rooki checkered hairline accent across the top edge
        make_checkered_bar(root, tk, height=4).pack(fill="x")

        # Auto-fit board cleanly on 720p/768p budget laptops without clipping clocks or buttons
        board_size = min(608, max(432, ((win_h - 138) // 8) * 8))
        main = tk.Frame(root, bg=p.BG_DARK)
        main.pack(fill="both", expand=True, padx=14, pady=10)

        # Left column: top clock strip + [eval bar | chessboard] + bottom clock strip
        left_col = tk.Frame(main, bg=p.BG_DARK)
        left_col.pack(side="left", anchor="n")

        top_bar = tk.Frame(
            left_col, bg=p.BG_CARD, padx=10, pady=4,
            highlightthickness=1, highlightbackground=p.BORDER,
        )
        top_bar.pack(fill="x", pady=(0, 6))
        top_player_var = tk.StringVar(value="♟ ROOKI.exe (Black)")
        top_clock_var = tk.StringVar(value="∞")
        tk.Label(top_bar, textvariable=top_player_var, bg=p.BG_CARD, fg=p.TEXT_MUTED, font=("Segoe UI", 9, "bold")).pack(side="left")
        top_clock_lbl = tk.Label(top_bar, textvariable=top_clock_var, bg=p.SEC_BTN, fg=p.TEXT, font=("Consolas", 11, "bold"), padx=10, pady=2)
        top_clock_lbl.pack(side="right")

        board_row = tk.Frame(left_col, bg=p.BG_DARK)
        board_row.pack()

        # Evaluation bar (left of board)
        eval_canvas = tk.Canvas(
            board_row, width=22, height=board_size, bg=p.BG_HEADER, highlightthickness=1,
            highlightbackground=p.BORDER,
        )
        eval_canvas.pack(side="left", padx=(0, 8), anchor="n")

        # Main 8x8 board canvas
        canvas = tk.Canvas(
            board_row, width=board_size, height=board_size, bg=p.BG_DARK,
            highlightthickness=2, highlightbackground=p.BORDER_GLOW,
        )
        canvas.pack(side="left", anchor="n")

        bot_bar = tk.Frame(
            left_col, bg=p.BG_CARD, padx=10, pady=4,
            highlightthickness=1, highlightbackground=p.BORDER,
        )
        bot_bar.pack(fill="x", pady=(6, 0))
        bot_player_var = tk.StringVar(value="You (White)")
        bot_clock_var = tk.StringVar(value="∞")
        tk.Label(bot_bar, textvariable=bot_player_var, bg=p.BG_CARD, fg=p.TEXT, font=("Segoe UI", 9, "bold")).pack(side="left")
        bot_clock_lbl = tk.Label(bot_bar, textvariable=bot_clock_var, bg=p.SEC_BTN, fg=p.TEXT, font=("Consolas", 11, "bold"), padx=10, pady=2)
        bot_clock_lbl.pack(side="right")

        # Sidebar
        side = tk.Frame(
            main, bg=p.BG_PANEL, padx=12, pady=10,
            highlightthickness=1, highlightbackground=p.BORDER_SOFT,
        )
        side.pack(side="left", fill="both", expand=True, padx=(14, 0))

        avatar_sprites = load_avatar_sprites(tk, size=112)
        piece_sprite_cache: dict[str, dict[tuple[bool, int], object]] = {}

        def get_piece_sprites(theme_key: str) -> dict[tuple[bool, int], object]:
            if theme_key not in piece_sprite_cache:
                theme_obj = THEMES.get(theme_key, THEMES["rooki_plum"])
                try:
                    piece_sprite_cache[theme_key] = _build_smooth_piece_sprites(
                        theme_obj,
                        round(board_size / 8.0),
                        tk,
                        supersample=self.settings.board_supersample,
                    )
                except Exception:
                    piece_sprite_cache[theme_key] = {}
            return piece_sprite_cache[theme_key]

        vtuber_card = tk.Frame(side, bg=p.BG_HEADER, highlightbackground=p.VIOLET, highlightthickness=2, padx=8, pady=6)
        vtuber_card.pack(fill="x", pady=(0, 6))
        headpat_state = {"until": 0.0}

        def _on_board_headpat() -> None:
            headpat_state["until"] = time.monotonic() + 2.2
            self.avatar_director.trigger_headpat()
            self.sfx.play("sparkle")
            line = self.personality.blush_reaction()
            self.last_commentary = line
            commentary_var.set(line)
            if self.overlay_state is not None:
                self.overlay_state.update(mood="shy", emotion="shy", message=line)

        avatar_canvas: AnimatedAvatarCanvas | None = None
        if avatar_sprites:
            avatar_canvas = AnimatedAvatarCanvas(
                vtuber_card, tk, avatar_sprites, size=112, bg=p.BG_STAGE, on_headpat=_on_board_headpat,
            )
            avatar_canvas.canvas.pack(side="left", padx=(0, 8))
        vt_info = tk.Frame(vtuber_card, bg=p.BG_HEADER)
        vt_info.pack(side="left", fill="both", expand=True)
        vt_head_row = tk.Frame(vt_info, bg=p.BG_HEADER)
        vt_head_row.pack(fill="x")
        vt_title_var = tk.StringVar(
            value=("😈 EVIL ROOKI" if self.profile_manager.is_evil else "♟ ROOKI.exe")
        )
        tk.Label(
            vt_head_row, textvariable=vt_title_var, bg=p.BG_HEADER, fg=p.TEXT,
            font=("Segoe UI", 11, "bold"), anchor="w",
        ).pack(side="left")

        evil_pill_var = tk.StringVar(value=("😈 Evil" if self.profile_manager.is_evil else "🌸 Normal"))
        evil_pill_btn = tk.Button(
            vt_head_row, textvariable=evil_pill_var,
            bg=(p.EVIL if self.profile_manager.is_evil else p.SEC_BTN),
            fg="#ffffff", relief="flat", bd=0, padx=6, pady=2, font=("Segoe UI", 7, "bold"),
        )
        evil_pill_btn.pack(side="right")

        def _toggle_board_persona() -> None:
            prof = self.profile_manager.toggle()
            is_ev = prof.name == "evil"
            vt_title_var.set("😈 EVIL ROOKI" if is_ev else "♟ ROOKI.exe")
            evil_pill_var.set("😈 Evil" if is_ev else "🌸 Normal")
            evil_pill_btn.configure(bg=(p.EVIL if is_ev else p.SEC_BTN))
            vtuber_card.configure(highlightbackground=(p.EVIL_GLOW if is_ev else p.VIOLET))
            line = (
                "Heh heh heh... Evil Rooki has entered the board. Prepare to suffer!"
                if is_ev
                else "Back to normal Rooki! Let's play our best chess together!"
            )
            self._speak(line)
            commentary_var.set(line)

        evil_pill_btn.configure(command=_toggle_board_persona, cursor="hand2")
        evil_pill_btn.bind(
            "<Enter>",
            lambda _e: evil_pill_btn.configure(bg=(p.EVIL_HOVER if self.profile_manager.is_evil else p.SEC_HOVER)),
            add="+",
        )
        evil_pill_btn.bind(
            "<Leave>",
            lambda _e: evil_pill_btn.configure(bg=(p.EVIL if self.profile_manager.is_evil else p.SEC_BTN)),
            add="+",
        )

        mode_var = tk.StringVar(
            value=(
                "vision_target"
                if self.vision_target_only
                else ("puzzles" if self.start_puzzles else "vs_rooki")
            )
        )
        diff_var = tk.StringVar(value=self.selector.difficulty.value)
        style_var = tk.StringVar(value=self.selector.style.value)
        clock_var = tk.StringVar(value=self.time_control)
        theme_var = tk.StringVar(value=self.theme_name)
        status_var = tk.StringVar(value="Your turn (White)")
        opening_var = tk.StringVar(value="Opening: Standard Start")
        eval_var = tk.StringVar(value=self.last_eval_text)
        captured_var = tk.StringVar(value="Material: Even")
        level_var = tk.StringVar(value="Lv.1 • 0/100 XP")
        commentary_var = tk.StringVar(value=self.last_commentary)
        explain_var = tk.StringVar(value=self.last_explanation)

        def refresh_level_badge() -> None:
            p = self.memory.progression_summary()
            streak_s = f" • 🔥{p['win_streak']}" if p["win_streak"] >= 2 else ""
            level_var.set(f"⭐ Lv.{p['level']} ({p['xp_in_level']}/{p['xp_for_next']} XP){streak_s} • 🧩{p['puzzles_solved']}")

        refresh_level_badge()

        tk.Label(vt_info, textvariable=level_var, bg=p.BG_HEADER, fg=p.GOLD, font=("Segoe UI", 8, "bold"), anchor="w").pack(fill="x")
        tk.Label(vt_info, textvariable=status_var, bg=p.BG_HEADER, fg=p.EMERALD_TEXT, font=("Segoe UI", 9, "bold"), anchor="w", justify="left", wraplength=200).pack(fill="x", pady=(1, 1))
        tk.Label(vt_info, textvariable=opening_var, bg=p.BG_HEADER, fg=p.LAVENDER, font=("Segoe UI", 8), anchor="w", justify="left", wraplength=200).pack(fill="x")
        tk.Label(vt_info, textvariable=eval_var, bg=p.BG_HEADER, fg=p.TEXT, font=("Segoe UI", 8), anchor="w", justify="left", wraplength=200).pack(fill="x", pady=(1, 0))
        tk.Label(vt_info, textvariable=captured_var, bg=p.BG_HEADER, fg=p.GOLD_SOFT, font=("Segoe UI", 8), anchor="w", justify="left", wraplength=200).pack(fill="x", pady=(1, 0))

        # Commentary box
        talk_frame = tk.Frame(
            side, bg=p.BG_CARD, padx=8, pady=7,
            highlightthickness=1, highlightbackground=p.BORDER,
        )
        talk_frame.pack(fill="x", pady=(0, 6))
        tk.Label(talk_frame, text="ROOKI SAYS", bg=p.BG_CARD, fg=p.LAVENDER, font=("Segoe UI", 8, "bold"), anchor="w").pack(fill="x")
        tk.Label(talk_frame, textvariable=commentary_var, bg=p.BG_CARD, fg=p.TEXT, font=("Segoe UI", 9), anchor="w", justify="left", wraplength=310).pack(fill="x", pady=(2, 5))
        tk.Label(talk_frame, text="MOVE IDEA", bg=p.BG_CARD, fg=p.EMERALD_TEXT, font=("Segoe UI", 8, "bold"), anchor="w").pack(fill="x")
        tk.Label(talk_frame, textvariable=explain_var, bg=p.BG_CARD, fg=p.TEXT_MUTED, font=("Segoe UI", 9), anchor="w", justify="left", wraplength=310).pack(fill="x", pady=(2, 0))

        # Quick Ask Rooki input bar (works 100% offline with zero mic!)
        ask_row = tk.Frame(side, bg=p.BG_PANEL)
        ask_row.pack(fill="x", pady=(0, 6))
        ask_var = tk.StringVar()
        ask_entry = tk.Entry(
            ask_row, textvariable=ask_var, bg=p.BG_INPUT, fg=p.TEXT,
            insertbackground=p.LAVENDER, relief="flat", font=("Segoe UI", 9),
            highlightthickness=1, highlightbackground=p.BORDER, highlightcolor=p.LAVENDER,
        )
        ask_entry.pack(side="left", fill="x", expand=True, ipady=4, padx=(0, 4))

        def ask_rooki(_event=None) -> None:
            q = ask_var.get().strip()
            if not q:
                return
            ask_var.set("")
            opening = detect_opening(self.board)
            last_san = ""
            if self.board.move_stack:
                prev_b = self.board.copy(stack=True)
                last_mv = prev_b.pop()
                last_san = prev_b.san(last_mv)
            ans = self.personality.answer_question(
                q,
                board=self.board,
                eval_text=self.last_eval_text.removeprefix("Eval: ").strip(),
                last_move_san=last_san or None,
                opening_name=f"{opening.name} ({opening.eco})" if opening else None,
                explanation=self.last_explanation,
            )
            self._speak(ans)
            commentary_var.set(ans)

        ask_entry.bind("<Return>", ask_rooki)
        ask_btn = tk.Button(
            ask_row, text="Ask Rooki", command=ask_rooki,
            bg=p.VIOLET, fg="#fff", activebackground=p.VIOLET_HOVER, relief="flat", padx=9, pady=4, font=("Segoe UI", 8, "bold"),
        )
        ask_btn.pack(side="right")
        bind_button_hover(ask_btn, p.VIOLET, p.VIOLET_HOVER)

        # Compact 2-column selectors (Difficulty, Clock, Style, Theme, Mode)
        ctrl_grid = tk.Frame(side, bg=p.BG_PANEL)
        ctrl_grid.pack(fill="x", pady=(0, 6))
        tk.Label(ctrl_grid, text="Skill:", bg=p.BG_PANEL, fg=p.TEXT_MUTED, font=("Segoe UI", 8)).grid(row=0, column=0, sticky="w", pady=2)
        diff_combo = ttk.Combobox(ctrl_grid, textvariable=diff_var, values=tuple(d.value for d in DifficultyLevel), state="readonly", width=11)
        diff_combo.grid(row=0, column=1, sticky="ew", padx=(4, 8), pady=2)

        tk.Label(ctrl_grid, text="Clock:", bg=p.BG_PANEL, fg=p.TEXT_MUTED, font=("Segoe UI", 8)).grid(row=0, column=2, sticky="w", pady=2)
        clock_combo = ttk.Combobox(ctrl_grid, textvariable=clock_var, values=tuple(TIME_CONTROLS.keys()), state="readonly", width=11)
        clock_combo.grid(row=0, column=3, sticky="ew", padx=(4, 0), pady=2)

        tk.Label(ctrl_grid, text="Style:", bg=p.BG_PANEL, fg=p.TEXT_MUTED, font=("Segoe UI", 8)).grid(row=1, column=0, sticky="w", pady=2)
        style_combo = ttk.Combobox(ctrl_grid, textvariable=style_var, values=tuple(s.value for s in PlayingStyle), state="readonly", width=11)
        style_combo.grid(row=1, column=1, sticky="ew", padx=(4, 8), pady=2)

        tk.Label(ctrl_grid, text="Theme:", bg=p.BG_PANEL, fg=p.TEXT_MUTED, font=("Segoe UI", 8)).grid(row=1, column=2, sticky="w", pady=2)
        theme_combo = ttk.Combobox(ctrl_grid, textvariable=theme_var, values=tuple(THEMES.keys()), state="readonly", width=11)
        theme_combo.grid(row=1, column=3, sticky="ew", padx=(4, 0), pady=2)

        tk.Label(ctrl_grid, text="Mode:", bg=p.BG_PANEL, fg=p.TEXT_MUTED, font=("Segoe UI", 8)).grid(row=2, column=0, sticky="w", pady=2)
        mode_combo = ttk.Combobox(ctrl_grid, textvariable=mode_var, values=("vs_rooki", "puzzles", "vision_target"), state="readonly", width=11)
        mode_combo.grid(row=2, column=1, columnspan=3, sticky="ew", padx=(4, 0), pady=2)
        ctrl_grid.columnconfigure(1, weight=1)
        ctrl_grid.columnconfigure(3, weight=1)

        # Scrollable Move History box with Replay Scrubbing + FEN/PGN Import + Copy PGN
        hist_frame = tk.Frame(
            side, bg=p.BG_CARD, padx=8, pady=6,
            highlightthickness=1, highlightbackground=p.BORDER,
        )
        hist_frame.pack(fill="both", expand=True, pady=(0, 6))
        hist_head = tk.Frame(hist_frame, bg=p.BG_CARD)
        hist_head.pack(fill="x")
        tk.Label(hist_head, text="MOVES  (H=Hint • F=Flip • Ctrl+Z=Undo)", bg=p.BG_CARD, fg=p.EMERALD_TEXT, font=("Segoe UI", 7, "bold"), anchor="w").pack(side="left")

        def copy_pgn() -> None:
            pgn_txt = str(chess.pgn.Game.from_board(self.board))
            root.clipboard_clear()
            root.clipboard_append(pgn_txt)
            status_var.set("Copied PGN to clipboard!")

        def import_fen_or_pgn() -> None:
            import io

            dlg = tk.Toplevel(root)
            dlg.title("Load FEN Position or PGN Game")
            dlg.configure(bg=p.BG_PANEL)
            dlg.geometry("460x260")
            dlg.transient(root)
            apply_rooki_window_icon(dlg, tk)
            tk.Label(
                dlg, text="Paste a chess FEN string OR a full PGN game below:",
                bg=p.BG_PANEL, fg=p.TEXT, font=("Segoe UI", 9, "bold"), anchor="w",
            ).pack(fill="x", padx=12, pady=(10, 4))
            txt = tk.Text(dlg, height=8, bg=p.BG_INPUT, fg=p.TEXT, insertbackground=p.LAVENDER, font=("Consolas", 9), relief="flat", padx=8, pady=6)
            txt.pack(fill="both", expand=True, padx=12, pady=4)

            def _apply() -> None:
                raw = txt.get("1.0", "end").strip()
                if not raw:
                    return
                loaded_board = None
                try:
                    loaded_board = chess.Board(raw)
                except ValueError:
                    try:
                        game = chess.pgn.read_game(io.StringIO(raw))
                        if game is not None:
                            loaded_board = game.end().board()
                    except Exception:
                        loaded_board = None
                if loaded_board is None or not loaded_board.is_valid():
                    messagebox.showerror("Invalid FEN / PGN", "Could not parse a valid FEN or PGN position.", parent=dlg)
                    return
                self.board = loaded_board
                self.replay_ply = None
                self.selected_square = None
                self.legal_targets = []
                self.hint_move = None
                if mode_var.get() == "puzzles":
                    mode_var.set("vs_rooki")
                dlg.destroy()
                status_var.set(f"Loaded custom position ({self.board.ply()} plies)!")
                self._speak("Ooh, custom position loaded! Let's analyze and play from here!")
                draw_board()

            bf = tk.Frame(dlg, bg=p.BG_PANEL)
            bf.pack(fill="x", padx=12, pady=8)
            b_load = tk.Button(bf, text="Load Position", command=_apply, bg=p.EMERALD, fg="#fff", relief="flat", padx=12, pady=5, font=("Segoe UI", 9, "bold"))
            b_load.pack(side="left")
            bind_button_hover(b_load, p.EMERALD, p.EMERALD_HOVER)
            b_cancel = tk.Button(bf, text="Cancel", command=dlg.destroy, bg=p.SEC_BTN, fg="#fff", relief="flat", padx=10, pady=5)
            b_cancel.pack(side="right")
            bind_button_hover(b_cancel, p.SEC_BTN, p.SEC_HOVER)

        b_cpgn = tk.Button(
            hist_head, text="Copy PGN", command=copy_pgn,
            bg=p.SEC_BTN, fg=p.TEXT, relief="flat", padx=5, pady=1, font=("Segoe UI", 7, "bold"),
        )
        b_cpgn.pack(side="right")
        bind_button_hover(b_cpgn, p.SEC_BTN, p.SEC_HOVER)
        b_ifpgn = tk.Button(
            hist_head, text="📥 FEN/PGN", command=import_fen_or_pgn,
            bg=p.VIOLET, fg=p.TEXT, relief="flat", padx=5, pady=1, font=("Segoe UI", 7, "bold"),
        )
        b_ifpgn.pack(side="right", padx=(0, 4))
        bind_button_hover(b_ifpgn, p.VIOLET, p.VIOLET_HOVER)

        moves_text = tk.Text(
            hist_frame, height=3, bg=p.BG_INPUT, fg=p.TEXT, font=("Consolas", 9),
            relief="flat", wrap="word", state="disabled", padx=6, pady=4,
        )
        moves_text.pack(fill="both", expand=True, pady=(3, 3))

        scrub_row = tk.Frame(hist_frame, bg=p.BG_CARD)
        scrub_row.pack(fill="x")

        def scrub_to(target_ply: int | None) -> None:
            total = len(self.board.move_stack)
            if total == 0 or target_ply is None or target_ply >= total:
                self.replay_ply = None
            else:
                self.replay_ply = max(0, target_ply)
            draw_board()

        def scrub_delta(delta: int) -> None:
            total = len(self.board.move_stack)
            if total == 0:
                return
            cur = total if self.replay_ply is None else self.replay_ply
            nxt = cur + delta
            scrub_to(None if nxt >= total else max(0, nxt))

        for lbl, fn in (
            ("⏮", lambda: scrub_to(0)),
            ("◀", lambda: scrub_delta(-1)),
            ("▶", lambda: scrub_delta(1)),
            ("⏭ Live", lambda: scrub_to(None)),
        ):
            sb = tk.Button(
                scrub_row, text=lbl, command=fn,
                bg=p.SEC_BTN, fg=p.TEXT, relief="flat", padx=6, pady=2, font=("Segoe UI", 7, "bold"),
            )
            sb.pack(side="left", expand=True, fill="x", padx=1)
            bind_button_hover(sb, p.SEC_BTN, p.SEC_HOVER)

        def format_moves() -> str:
            replay = self.board.root()
            parts: list[str] = []
            for idx, move in enumerate(self.board.move_stack):
                if idx % 2 == 0:
                    parts.append(f"{idx // 2 + 1}.")
                parts.append(replay.san(move))
                replay.push(move)
            return " ".join(parts) if parts else "No moves yet — click or drag a piece to start!"

        def update_clock_labels() -> None:
            top_is_white = self.orientation == "black-bottom"
            top_name = (
                "♟ ROOKI.exe (White)"
                if (top_is_white and self.human_color == chess.BLACK)
                else ("♟ ROOKI.exe (Black)" if (not top_is_white and self.human_color == chess.WHITE) else ("White" if top_is_white else "Black"))
            )
            bot_name = (
                "You (White)"
                if (not top_is_white and self.human_color == chess.WHITE)
                else ("You (Black)" if (top_is_white and self.human_color == chess.BLACK) else ("White" if not top_is_white else "Black"))
            )
            if mode_var.get() == "vision_target":
                top_name = "Top (White)" if top_is_white else "Top (Black)"
                bot_name = "Bottom (Black)" if top_is_white else "Bottom (White)"
            top_player_var.set(top_name)
            bot_player_var.set(bot_name)

            if self.time_control == "unlimited":
                top_clock_var.set("∞")
                bot_clock_var.set("∞")
                top_clock_lbl.configure(bg=p.SEC_BTN, fg=p.TEXT_SUBTLE)
                bot_clock_lbl.configure(bg=p.SEC_BTN, fg=p.TEXT_SUBTLE)
                return

            top_sec = self.white_time if top_is_white else self.black_time
            bot_sec = self.black_time if top_is_white else self.white_time
            top_clock_var.set(format_clock(top_sec))
            bot_clock_var.set(format_clock(bot_sec))
            top_active = (self.board.turn == chess.WHITE) == top_is_white and not self.board.is_game_over() and not self._flagged_winner
            bot_active = not top_active and not self.board.is_game_over() and not self._flagged_winner
            top_clock_lbl.configure(
                bg=(p.DANGER if top_sec < 30.0 else (p.VIOLET if top_active else p.SEC_BTN)),
                fg="#ffffff",
            )
            bot_clock_lbl.configure(
                bg=(p.DANGER if bot_sec < 30.0 else (p.EMERALD if bot_active else p.SEC_BTN)),
                fg="#ffffff",
            )

        def draw_eval_bar() -> None:
            eval_canvas.delete("all")
            white_h = round(board_size * self.last_win_chance)
            if self.orientation == "white-bottom":
                eval_canvas.create_rectangle(0, 0, 22, board_size - white_h, fill=p.BG_HEADER, outline="")
                eval_canvas.create_rectangle(0, board_size - white_h, 22, board_size, fill=p.TEXT, outline="")
            else:
                eval_canvas.create_rectangle(0, 0, 22, white_h, fill=p.TEXT, outline="")
                eval_canvas.create_rectangle(0, white_h, 22, board_size, fill=p.BG_HEADER, outline="")

        def _display_board() -> chess.Board:
            if self.replay_ply is None or self.replay_ply >= len(self.board.move_stack):
                return self.board
            b = self.board.root()
            for mv in self.board.move_stack[: self.replay_ply]:
                b.push(mv)
            return b

        def draw_board() -> None:
            canvas.delete("all")
            view_board = _display_board()
            theme = THEMES.get(self.theme_name, THEMES["classic"])
            cell = board_size / 8.0
            last_move = view_board.peek() if view_board.move_stack else None
            highlight_sq: set[str] = set()
            if last_move is not None:
                highlight_sq.add(chess.square_name(last_move.from_square))
                highlight_sq.add(chess.square_name(last_move.to_square))
            checked_sq = (
                chess.square_name(view_board.king(view_board.turn))
                if view_board.is_check() and view_board.king(view_board.turn) is not None
                else None
            )

            for row in range(8):
                for col in range(8):
                    sq_name = screen_square_to_chess(col, row, self.orientation)
                    sq_idx = chess.parse_square(sq_name)
                    x0, y0 = round(col * cell), round(row * cell)
                    x1, y1 = round((col + 1) * cell), round((row + 1) * cell)
                    is_light = (chess.square_file(sq_idx) + chess.square_rank(sq_idx)) % 2 == 1
                    rgb = theme.light_rgb if is_light else theme.dark_rgb
                    if sq_name in highlight_sq:
                        rgb = theme.highlight_rgb
                    if sq_name == self.selected_square and self.replay_ply is None:
                        rgb = theme.select_rgb
                    if sq_name == checked_sq:
                        rgb = theme.check_rgb
                    canvas.create_rectangle(x0, y0, x1, y1, fill=_rgb_to_hex(rgb), outline="")

                    coord_hex = _rgb_to_hex(theme.dark_rgb if is_light else theme.light_rgb)
                    if col == 0:
                        canvas.create_text(x0 + 6, y0 + 10, text=sq_name[1], fill=coord_hex, font=("Segoe UI", 8, "bold"))
                    if row == 7:
                        canvas.create_text(x1 - 8, y1 - 9, text=sq_name[0], fill=coord_hex, font=("Segoe UI", 8, "bold"))

                    piece = view_board.piece_at(sq_idx)
                    if piece is not None:
                        smooth_map = get_piece_sprites(self.theme_name)
                        sp_img = smooth_map.get((piece.color, piece.piece_type))
                        if sp_img is not None:
                            canvas.create_image((x0 + x1) / 2, (y0 + y1) / 2, image=sp_img)
                        else:
                            fill = _rgb_to_hex(theme.white_piece_rgb if piece.color == chess.WHITE else theme.black_piece_rgb)
                            outline = _rgb_to_hex(theme.white_outline_rgb if piece.color == chess.WHITE else theme.black_outline_rgb)
                            polys, circles = _piece_polygons_norm(piece.piece_type)
                            cw, ch = x1 - x0, y1 - y0
                            for poly in polys:
                                coords: list[float] = []
                                for px, py in poly:
                                    coords.extend([x0 + px * cw, y0 + py * ch])
                                canvas.create_polygon(*coords, fill=fill, outline=outline, width=2)
                            for cx, cy, r in circles:
                                rad = r * min(cw, ch)
                                canvas.create_oval(
                                    x0 + cx * cw - rad, y0 + cy * ch - rad,
                                    x0 + cx * cw + rad, y0 + cy * ch + rad,
                                    fill=fill, outline=outline, width=2,
                                )
                        if sq_name in self.legal_targets and self.replay_ply is None:
                            # Capture target ring
                            canvas.create_oval(x0 + 4, y0 + 4, x1 - 4, y1 - 4, outline="#10b981", width=4)
                    elif sq_name in self.legal_targets and self.replay_ply is None:
                        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                        canvas.create_oval(cx - 9, cy - 9, cx + 9, cy + 9, fill="#354438", outline="#94d2bd", width=1)

            # Draw optional gold Hint arrow cleanly on top
            if self.replay_ply is None and self.hint_move is not None and self.hint_move in view_board.legal_moves:
                fc, fr = chess_square_to_screen(chess.square_name(self.hint_move.from_square), self.orientation)
                tc, tr = chess_square_to_screen(chess.square_name(self.hint_move.to_square), self.orientation)
                canvas.create_line(
                    (fc + 0.5) * cell, (fr + 0.5) * cell,
                    (tc + 0.5) * cell, (tr + 0.5) * cell,
                    fill="#f59e0b", width=7, arrow="last", arrowshape=(16, 20, 7), capstyle="round",
                )

            if self.replay_ply is not None:
                canvas.create_rectangle(6, 6, 172, 28, fill="#1e1b4b", outline="#a855f7")
                canvas.create_text(89, 17, text=f"REPLAY: Move {self.replay_ply}/{len(self.board.move_stack)}", fill="#fde68a", font=("Segoe UI", 8, "bold"))

            if mode_var.get() == "puzzles":
                pz = self.puzzle_session.current
                opening_var.set(f"🧩 {pz.title} ({pz.theme} • ~{pz.rating})")
            else:
                opening = detect_opening(view_board)
                opening_var.set(f"Opening: {opening.name} ({opening.eco})" if opening else "Opening: —")
            w_cap, b_cap, mat_diff = compute_captured_material(view_board)
            if mat_diff > 0:
                captured_var.set(f"White +{mat_diff}  {w_cap}")
            elif mat_diff < 0:
                captured_var.set(f"Black +{-mat_diff}  {b_cap}")
            elif w_cap or b_cap:
                captured_var.set(f"Even  {w_cap}{b_cap}")
            else:
                captured_var.set("Material: Even")
            moves_text.configure(state="normal")
            moves_text.delete("1.0", "end")
            moves_text.insert("1.0", format_moves())
            moves_text.see("end")
            moves_text.configure(state="disabled")
            eval_var.set(self.last_eval_text)
            commentary_var.set(self.last_commentary)
            explain_var.set(self.last_explanation)
            update_clock_labels()
            draw_eval_bar()
            if self.overlay_state is not None:
                self.overlay_state.update(
                    fen=view_board.fen(),
                    last_move_uci=(last_move.uci() if last_move else ""),
                    orientation=self.orientation,
                )

        def finish_game_if_over() -> bool:
            if not self.board.is_game_over():
                return False
            res = self.board.result(claim_draw=True)
            status = "mate" if self.board.is_checkmate() else "draw"
            rooki_won: bool | None = None
            if self.board.is_checkmate():
                winner_color = not self.board.turn
                winner = "White" if winner_color == chess.WHITE else "Black"
                status_var.set(f"Checkmate! {winner} wins ({res})")
                rooki_won = (winner_color != self.human_color)
                self.sfx.play("victory" if not rooki_won else "defeat")
            else:
                status_var.set(f"Game drawn ({res})")
                self.sfx.play("start")
            self._speak(self.personality.game_end(status, rooki_won=rooki_won))
            try:
                pgn_game = chess.pgn.Game.from_board(self.board)
                pgn_game.headers["White"] = "You" if self.human_color == chess.WHITE else "Rooki"
                pgn_game.headers["Black"] = "Rooki" if self.human_color == chess.WHITE else "You"
                pgn_game.headers["Result"] = res
                self.memory.save_game(res, str(pgn_game), self.board.ply())
                if mode_var.get() == "vs_rooki":
                    player_won = (rooki_won is False)
                    drew = not self.board.is_checkmate()
                    prog = self.memory.record_game_outcome(won=player_won, drew=drew)
                    if self.board.is_checkmate() and player_won:
                        self.memory.unlock_achievement("checkmate_royalty")
                    if prog.get("leveled_up"):
                        self.sfx.play("level_up")
                        status_var.set(f"⭐ LEVEL UP! Training Arc Lv.{prog['level']}!")
                    elif prog.get("unlocked"):
                        status_var.set(f"🏅 Unlocked: {prog['unlocked'][0]}!")
                    refresh_level_badge()
            except Exception:
                pass
            draw_board()
            return True

        def trigger_rooki_move() -> None:
            if (
                mode_var.get() != "vs_rooki"
                or self.paused
                or self.emergency_stop.is_triggered
                or self.thinking
                or self.board.is_game_over()
                or self.board.turn == self.human_color
            ):
                return
            self.thinking = True
            status_var.set("Rooki is thinking…")
            snapshot = self.board.copy(stack=True)
            chosen_style = style_var.get()
            chosen_diff = diff_var.get()

            def worker() -> None:
                try:
                    selected = self.selector.select_move(
                        snapshot, style=chosen_style, difficulty=chosen_diff
                    )
                except Exception as exc:
                    root.after(0, lambda: _on_rooki_error(str(exc)))
                    return
                root.after(0, lambda: _apply_rooki_move(selected))

            threading.Thread(target=worker, daemon=True).start()

        def _on_rooki_error(err: str) -> None:
            self.thinking = False
            status_var.set(f"Engine error: {err}")

        def _play_move_sfx(board_before: chess.Board, move: chess.Move, board_after: chess.Board) -> None:
            if board_after.is_check():
                self.sfx.play("check")
            elif move.promotion is not None:
                self.sfx.play("promote")
            elif board_before.is_castling(move):
                self.sfx.play("castle")
            elif board_before.is_capture(move):
                self.sfx.play("capture")
            else:
                self.sfx.play("move")

        def _apply_rooki_move(selected) -> None:
            self.thinking = False
            if self.paused or self.emergency_stop.is_triggered:
                return
            if selected.move not in self.board.legal_moves:
                draw_board()
                return
            self.hint_move = None
            before = self.board.copy(stack=False)
            mover_color = self.board.turn
            line = self.personality.narrate_verified_move(
                before,
                selected.move,
                by_rooki=True,
                commentary_style=self.settings.commentary_style,
            )
            self.board.push(selected.move)
            self._publish_verified_move_events(
                before, selected.move, self.board, by_rooki=True, tactics=selected.tactics
            )
            if self.time_control != "unlimited" and self.time_increment > 0:
                if mover_color == chess.WHITE:
                    self.white_time += self.time_increment
                else:
                    self.black_time += self.time_increment
            self._clock_last_tick = time.monotonic()
            _play_move_sfx(before, selected.move, self.board)
            self.last_explanation = selected.explanation
            if selected.evaluation is not None:
                self.last_eval_text = f"Eval: {selected.evaluation.formatted_eval} ({selected.source})"
                self.last_win_chance = selected.evaluation.win_chance_white
            else:
                facts = analyze_position_facts(self.board)
                mat = facts.material_white_pawns
                side_lbl = "White" if mat > 0 else ("Black" if mat < 0 else "Equal")
                self.last_eval_text = f"Material: {mat:+d} ({side_lbl}) • {selected.source}"
                self.last_win_chance = max(0.1, min(0.9, 0.5 + mat * 0.04))
            opening = detect_opening(self.board)
            if opening is not None and opening.name != self._announced_opening and self.board.ply() >= 3:
                self._announced_opening = opening.name
                line = f"{self.personality.opening_comment(opening.name)} {line}"
            if not finish_game_if_over():
                self._speak(line)
                turn_str = "White" if self.board.turn == chess.WHITE else "Black"
                status_var.set(f"Your turn ({turn_str})")
                draw_board()

        def load_next_puzzle(*, random_pick: bool = True) -> None:
            pz = self.puzzle_session.load_random() if random_pick else self.puzzle_session.load_puzzle(0)
            self.board = self.puzzle_session.board.copy(stack=True)
            self.replay_ply = None
            self.orientation = "white-bottom" if self.board.turn == chess.WHITE else "black-bottom"
            self.human_color = self.board.turn
            self.selected_square = None
            self.legal_targets = []
            self.hint_move = None
            side_txt = "White" if self.board.turn == chess.WHITE else "Black"
            status_var.set(f"🧩 {pz.title} — {side_txt} to move! (Streak: {self.puzzle_session.streak})")
            self.last_explanation = f"Theme: {pz.theme} (~{pz.rating}). Click 💡 Hint if stuck!"
            self.sfx.play("start")
            self._speak(f"Puzzle time! {pz.title} — {side_txt} to move and find the winning tactic!")
            draw_board()

        def apply_player_move(move: chess.Move) -> None:
            if self._flagged_winner:
                return
            self.replay_ply = None
            self.hint_move = None

            # Tactical Puzzle Mode handler!
            if mode_var.get() == "puzzles":
                pz = self.puzzle_session.current
                before = self.board.copy(stack=False)
                outcome, _opp_reply = self.puzzle_session.submit_move(move)
                if outcome == "wrong":
                    self.sfx.play("blunder_trombone")
                    status_var.set(f"Not quite! Try again — 💡 {pz.hint}")
                    self.last_explanation = f"Hint: {pz.hint}"
                    self._speak("Ooh, close, try another tactic! Check the hint if you want a clue!")
                    self.selected_square = None
                    self.legal_targets = []
                    draw_board()
                    return
                if outcome == "illegal":
                    return
                self.board = self.puzzle_session.board.copy(stack=True)
                self.selected_square = None
                self.legal_targets = []
                if outcome == "solved":
                    self.event_bus.publish(
                        RookiEvent(EventKind.PUZZLE_COMPLETED, "practice_board", payload={"title": pz.title})
                    )
                    prog = self.memory.record_puzzle_solved(streak=self.puzzle_session.streak)
                    self.sfx.play("level_up" if prog.get("leveled_up") else "sparkle")
                    badge_msg = f" • Unlocked {prog['unlocked'][0]}!" if prog.get("unlocked") else ""
                    status_var.set(f"✅ SOLVED! +{prog['gained']} XP (Streak: {self.puzzle_session.streak}){badge_msg}")
                    self.last_explanation = pz.explanation
                    self._speak(f"BOOM! Puzzle solved! {pz.explanation}")
                    refresh_level_badge()
                    draw_board()
                    root.after(1800, lambda: load_next_puzzle(random_pick=True) if mode_var.get() == "puzzles" else None)
                else:
                    _play_move_sfx(before, move, self.board)
                    status_var.set("✨ Brilliant! Keep going — find the finishing blow!")
                    self._speak("Ooh, nice move! Keep going, finish the combination!")
                    draw_board()
                return

            before = self.board.copy(stack=False)
            mover_color = self.board.turn
            san = self.board.san(move)
            was_castle = before.is_castling(move)
            self.board.push(move)
            self._publish_verified_move_events(before, move, self.board, by_rooki=False)
            if was_castle:
                try:
                    if self.memory.unlock_achievement("castle_master"):
                        refresh_level_badge()
                except Exception:
                    pass
            if self.time_control != "unlimited" and self.time_increment > 0:
                if mover_color == chess.WHITE:
                    self.white_time += self.time_increment
                else:
                    self.black_time += self.time_increment
            self._clock_last_tick = time.monotonic()
            _play_move_sfx(before, move, self.board)
            self.selected_square = None
            self.legal_targets = []
            if mode_var.get() == "vs_rooki":
                if not self.board.is_game_over():
                    self._speak(
                        self.personality.opponent_move(
                            san,
                            board_before=before,
                            move=move,
                            commentary_style=self.settings.commentary_style,
                        )
                    )
            else:
                turn_str = "White" if self.board.turn == chess.WHITE else "Black"
                status_var.set(f"Vision Target • {turn_str} to move (last: {san})")
            draw_board()
            if not finish_game_if_over():
                root.after(140, trigger_rooki_move)

        def prompt_promotion(from_sq: int, to_sq: int) -> None:
            self._pending_promo = (from_sq, to_sq)
            status_var.set("Promotion! Press Q, R, B, or N (or click below)")
            dlg = tk.Toplevel(root)
            dlg.title("Choose promotion")
            dlg.configure(bg=p.BG_HEADER)
            dlg.transient(root)
            dlg.grab_set()
            apply_rooki_window_icon(dlg, tk)

            def pick(piece_type: int) -> None:
                self._pending_promo = None
                dlg.destroy()
                mv = chess.Move(from_sq, to_sq, promotion=piece_type)
                if mv in self.board.legal_moves:
                    apply_player_move(mv)

            for label, pt in (("Queen (Q)", chess.QUEEN), ("Rook (R)", chess.ROOK), ("Bishop (B)", chess.BISHOP), ("Knight (N)", chess.KNIGHT)):
                pb = tk.Button(
                    dlg, text=label, command=lambda p=pt: pick(p),
                    bg=p.VIOLET, fg="#fff", relief="flat", padx=12, pady=8, font=("Segoe UI", 9, "bold"),
                )
                pb.pack(side="left", padx=4, pady=8)
                bind_button_hover(pb, p.VIOLET, p.VIOLET_HOVER)

            def on_promo_key(ev) -> None:
                key_map = {"q": chess.QUEEN, "r": chess.ROOK, "b": chess.BISHOP, "n": chess.KNIGHT}
                pt = key_map.get(ev.char.lower())
                if pt is not None:
                    pick(pt)

            dlg.bind("<Key>", on_promo_key)

        def on_click(event) -> None:
            if self.thinking or self.board.is_game_over():
                return
            cell = board_size / 8.0
            col = min(7, max(0, int(event.x // cell)))
            row = min(7, max(0, int(event.y // cell)))
            clicked = screen_square_to_chess(col, row, self.orientation)
            if self.selected_square and clicked in self.legal_targets:
                from_sq = chess.parse_square(self.selected_square)
                to_sq = chess.parse_square(clicked)
                promo_move = chess.Move(from_sq, to_sq, promotion=chess.QUEEN)
                normal_move = chess.Move(from_sq, to_sq)
                if promo_move in self.board.legal_moves:
                    prompt_promotion(from_sq, to_sq)
                    return
                if normal_move in self.board.legal_moves:
                    apply_player_move(normal_move)
                    return

            sq_idx = chess.parse_square(clicked)
            piece = self.board.piece_at(sq_idx)
            if piece is not None and piece.color == self.board.turn:
                if mode_var.get() == "vs_rooki" and piece.color != self.human_color:
                    return
                self.selected_square = clicked
                self.legal_targets = sorted({
                    chess.square_name(m.to_square)
                    for m in self.board.legal_moves
                    if m.from_square == sq_idx
                })
            else:
                self.selected_square = None
                self.legal_targets = []
            draw_board()

        # Also support drag-and-drop so Rooki's mouse controller can play on Vision Target mode!
        drag_origin: dict[str, str | None] = {"sq": None}

        def on_press(event) -> None:
            cell = board_size / 8.0
            col = min(7, max(0, int(event.x // cell)))
            row = min(7, max(0, int(event.y // cell)))
            drag_origin["sq"] = screen_square_to_chess(col, row, self.orientation)
            on_click(event)

        def on_release(event) -> None:
            origin = drag_origin.get("sq")
            drag_origin["sq"] = None
            if not origin or self.thinking or self.board.is_game_over():
                return
            cell = board_size / 8.0
            col = min(7, max(0, int(event.x // cell)))
            row = min(7, max(0, int(event.y // cell)))
            target = screen_square_to_chess(col, row, self.orientation)
            if target == origin:
                return
            from_sq = chess.parse_square(origin)
            to_sq = chess.parse_square(target)
            if chess.Move(from_sq, to_sq, promotion=chess.QUEEN) in self.board.legal_moves:
                prompt_promotion(from_sq, to_sq)
            elif chess.Move(from_sq, to_sq) in self.board.legal_moves:
                apply_player_move(chess.Move(from_sq, to_sq))

        canvas.bind("<ButtonPress-1>", on_press)
        canvas.bind("<ButtonRelease-1>", on_release)

        def on_theme_change(_event=None) -> None:
            self.theme_name = theme_var.get()
            self.settings.practice_board_theme = self.theme_name
            draw_board()

        def on_clock_change(_event=None) -> None:
            self.time_control = clock_var.get()
            base_sec, inc_sec = TIME_CONTROLS.get(self.time_control, (0, 0))
            self.white_time = float(base_sec)
            self.black_time = float(base_sec)
            self.time_increment = float(inc_sec)
            self._flagged_winner = None
            self._clock_last_tick = time.monotonic()
            update_clock_labels()

        def on_mode_change(_event=None) -> None:
            self.selected_square = None
            self.legal_targets = []
            self.replay_ply = None
            if mode_var.get() == "vision_target":
                status_var.set("Vision Target mode (permitted local board)")
                draw_board()
            elif mode_var.get() == "puzzles":
                load_next_puzzle(random_pick=True)
            else:
                turn_str = "White" if self.board.turn == chess.WHITE else "Black"
                status_var.set(f"Playing vs Rooki • {turn_str} to move")
                draw_board()
                root.after(120, trigger_rooki_move)

        theme_combo.bind("<<ComboboxSelected>>", on_theme_change)
        clock_combo.bind("<<ComboboxSelected>>", on_clock_change)
        mode_combo.bind("<<ComboboxSelected>>", on_mode_change)

        # Action buttons
        btn_row1 = tk.Frame(side, bg=p.BG_PANEL)
        btn_row1.pack(fill="x", pady=2)
        btn_row2 = tk.Frame(side, bg=p.BG_PANEL)
        btn_row2.pack(fill="x", pady=2)
        btn_row3 = tk.Frame(side, bg=p.BG_PANEL)
        btn_row3.pack(fill="x", pady=2)

        def new_game() -> None:
            if mode_var.get() == "puzzles":
                load_next_puzzle(random_pick=True)
                return
            self.board.reset()
            self.replay_ply = None
            self.selected_square = None
            self.legal_targets = []
            self.hint_move = None
            self._announced_opening = ""
            self.paused = False
            self._flagged_winner = None
            base_sec, inc_sec = TIME_CONTROLS.get(clock_var.get(), (0, 0))
            self.time_control = clock_var.get()
            self.white_time = float(base_sec)
            self.black_time = float(base_sec)
            self.time_increment = float(inc_sec)
            self._clock_last_tick = time.monotonic()
            self.emergency_stop.reset()
            self.last_eval_text = "Eval: 0.00 (Equal)"
            self.last_win_chance = 0.5
            self.last_explanation = "Fresh game started! Make your opening move!"
            self.sfx.play("start")
            self._speak(self.personality.game_start())
            status_var.set("New game • White to move")
            draw_board()
            root.after(150, trigger_rooki_move)

        def flip_board() -> None:
            self.orientation = "black-bottom" if self.orientation == "white-bottom" else "white-bottom"
            self.human_color = chess.WHITE if self.orientation == "white-bottom" else chess.BLACK
            self.selected_square = None
            self.legal_targets = []
            self.hint_move = None
            draw_board()
            root.after(150, trigger_rooki_move)

        def undo_move() -> None:
            if not self.board.move_stack or self.thinking:
                return
            self.board.pop()
            if mode_var.get() == "vs_rooki" and self.board.move_stack and self.board.turn != self.human_color:
                self.board.pop()
            self.selected_square = None
            self.legal_targets = []
            self.hint_move = None
            draw_board()

        def request_hint() -> None:
            if self.thinking or self.board.is_game_over():
                return
            if mode_var.get() == "puzzles":
                exp = self.puzzle_session.expected_move
                if exp is not None and exp in self.board.legal_moves:
                    self.hint_move = exp
                    self.last_explanation = f"💡 Puzzle Hint: {self.puzzle_session.current.hint}"
                    status_var.set(f"💡 Hint arrow shown! ({self.board.san(exp)})")
                    draw_board()
                return
            snap = self.board.copy(stack=True)
            status_var.set("Calculating best hint…")

            def _hint_worker() -> None:
                try:
                    best = self.selector.select_move(snap, style="competitive")
                except Exception as exc:
                    root.after(0, lambda e=str(exc): status_var.set(f"Hint failed: {e}"))
                    return

                def _show_hint() -> None:
                    if best.move in self.board.legal_moves:
                        self.hint_move = best.move
                        self.last_explanation = f"Hint: {best.san} — {best.explanation}"
                        status_var.set(f"💡 Hint: {best.san}")
                        draw_board()

                root.after(0, _show_hint)

            threading.Thread(target=_hint_worker, name="rooki-hint", daemon=True).start()

        sfx_btn_ref: dict[str, object] = {}
        mute_btn_ref: dict[str, object] = {}

        def toggle_sfx() -> None:
            self.sfx.enabled = not self.sfx.enabled
            if "btn" in sfx_btn_ref:
                sfx_btn_ref["btn"].configure(text=("🔊 SFX On" if self.sfx.enabled else "🔇 SFX Off"))
            if self.sfx.enabled:
                self.sfx.play("move")

        def toggle_voice_mute() -> None:
            if self.speech is None:
                status_var.set("Voice is disabled in settings.")
                return
            if self.speech.muted:
                self.speech.unmute()
                if "btn" in mute_btn_ref:
                    mute_btn_ref["btn"].configure(text="🎙 Voice On")
            else:
                self.speech.mute()
                if "btn" in mute_btn_ref:
                    mute_btn_ref["btn"].configure(text="🔇 Muted")

        def show_review() -> None:
            if not self.board.move_stack:
                messagebox.showinfo("Post-Game Review", "Play at least one move first!")
                return
            pgn = str(chess.pgn.Game.from_board(self.board))
            review = review_game_detailed(pgn, stockfish_path=self.settings.stockfish_path or None)

            dlg = tk.Toplevel(root)
            dlg.title("Rooki.exe — Post-Game Coach Review")
            dlg.configure(bg=p.BG_PANEL)
            dlg.geometry("540x420")
            dlg.transient(root)
            apply_rooki_window_icon(dlg, tk)

            head = tk.Frame(dlg, bg=p.BG_HEADER, padx=14, pady=10)
            head.pack(fill="x")
            if "smug" in avatar_sprites:
                tk.Label(head, image=avatar_sprites["smug"], bg=p.BG_HEADER, bd=0).pack(side="left", padx=(0, 12))
            info = tk.Frame(head, bg=p.BG_HEADER)
            info.pack(side="left", fill="both", expand=True)
            tk.Label(info, text="♟ Rooki's Post-Game Coaching", bg=p.BG_HEADER, fg=p.TEXT, font=("Segoe UI", 12, "bold"), anchor="w").pack(fill="x")
            tk.Label(info, text=f"Opening: {review.opening_name}", bg=p.BG_HEADER, fg=p.LAVENDER, font=("Segoe UI", 9), anchor="w").pack(fill="x", pady=(2, 0))
            tk.Label(info, text=f"Analyzer: {review.engine_used}  •  {review.total_plies} plies", bg=p.BG_HEADER, fg=p.EMERALD_TEXT, font=("Segoe UI", 8, "bold"), anchor="w").pack(fill="x", pady=(2, 0))

            body = tk.Text(
                dlg, bg=p.BG_INPUT, fg=p.TEXT, font=("Segoe UI", 9),
                relief="flat", wrap="word", padx=12, pady=10,
            )
            body.pack(fill="both", expand=True, padx=12, pady=10)
            body.insert("1.0", "KEY TAKEAWAYS & LESSONS:\n\n" + "\n\n".join(f"• {lesson}" for lesson in review.lessons))
            body.configure(state="disabled")

            foot = tk.Frame(dlg, bg=p.BG_PANEL, padx=12, pady=8)
            foot.pack(fill="x")
            b_rc = tk.Button(
                foot, text="📋 Copy Game PGN", command=copy_pgn,
                bg=p.SKY_BTN, fg="#fff", relief="flat", padx=12, pady=6, font=("Segoe UI", 9, "bold"),
            )
            b_rc.pack(side="left")
            bind_button_hover(b_rc, p.SKY_BTN, p.SKY_HOVER)
            b_rx = tk.Button(
                foot, text="Close", command=dlg.destroy,
                bg=p.SEC_BTN, fg="#fff", relief="flat", padx=14, pady=6, font=("Segoe UI", 9),
            )
            b_rx.pack(side="right")
            bind_button_hover(b_rx, p.SEC_BTN, p.SEC_HOVER)

        def do_emergency_stop() -> None:
            self.emergency_stop.trigger("Emergency stop clicked on Practice Board")
            self.paused = True
            self.profile_manager.on_emergency_stop()
            self.stream_director.update_state(emergency_stopped=True)
            self.commentary_scheduler.preempt_for_emergency_stop(self.speech)
            self.event_bus.publish(
                RookiEvent(EventKind.EMERGENCY_STOP_REQUESTED, "practice_board", priority=EventPriority.CRITICAL)
            )
            status_var.set("EMERGENCY STOPPED — Click New Game to resume")

        def toggle_chat_poll() -> None:
            if self.move_poll.active:
                winner_mv = self.move_poll.winning_move(self.board)
                self.move_poll.stop()
                if self.overlay_state is not None:
                    self.overlay_state.update(poll_text="")
                if winner_mv is not None and winner_mv in self.board.legal_moves:
                    status_var.set(f"🗳 Chat voted {self.board.san(winner_mv)}!")
                    apply_player_move(winner_mv)
                else:
                    status_var.set("🗳 Chat Vote closed (no legal votes cast).")
            else:
                if self.board.is_game_over():
                    return
                self.move_poll.start(self.board, duration_seconds=25.0)
                txt = self.move_poll.summary_text()
                status_var.set("🗳 " + txt)
                if self.overlay_state is not None:
                    self.overlay_state.update(poll_text=txt)
                self._speak("Chat vote is open! Drop a legal move in chat like e4 or Nf3!")

        for parent, specs in (
            (btn_row1, [("New / Next", new_game, p.EMERALD, p.EMERALD_HOVER), ("Flip", flip_board, p.SEC_BTN, p.SEC_HOVER), ("Undo", undo_move, p.SEC_BTN, p.SEC_HOVER), ("💡 Hint", request_hint, p.GOLD_BTN, p.GOLD_HOVER)]),
            (btn_row2, [("🔊 SFX On" if self.sfx.enabled else "🔇 SFX Off", toggle_sfx, p.GHOST_BTN, p.GHOST_HOVER), ("🎙 Voice On", toggle_voice_mute, p.GHOST_BTN, p.GHOST_HOVER), ("Review", show_review, p.SKY_BTN, p.SKY_HOVER), ("🗳 Vote", toggle_chat_poll, p.VIOLET, p.VIOLET_HOVER)]),
            (btn_row3, [("EMERGENCY STOP", do_emergency_stop, p.DANGER, p.DANGER_HOVER)]),
        ):
            for text, cmd, bg, hov in specs:
                b = tk.Button(
                    parent, text=text, command=cmd, bg=bg, fg="#ffffff",
                    activebackground=hov, activeforeground="#ffffff",
                    relief="flat", bd=0, font=("Segoe UI", 8, "bold"), padx=6, pady=6,
                )
                b.pack(side="left", expand=True, fill="x", padx=2)
                bind_button_hover(b, bg, hov)
                if "SFX" in text:
                    sfx_btn_ref["btn"] = b
                elif "Voice" in text:
                    mute_btn_ref["btn"] = b

        if self.start_puzzles:
            load_next_puzzle(random_pick=False)
        else:
            draw_board()

        # Live 2D VTuber lip-sync, natural eye blinking/winking, smooth breathing & speaking glow ticker
        now_t = time.monotonic()
        avatar_tick_state = {
            "next_blink": now_t + random.uniform(2.5, 4.8),
            "blink_until": 0.0,
            "winking": False,
            "border": p.VIOLET,
        }

        def _tick_avatar() -> None:
            if avatar_canvas is not None and avatar_sprites:
                now = time.monotonic()
                is_ev = self.profile_manager.is_evil
                if now >= avatar_tick_state["next_blink"]:
                    avatar_tick_state["blink_until"] = now + 0.14
                    avatar_tick_state["winking"] = (not is_ev) and (random.random() < 0.10)
                    avatar_tick_state["next_blink"] = now + random.uniform(2.8, 5.4)
                blinking = (now < avatar_tick_state["blink_until"]) and not avatar_tick_state["winking"]
                winking = (now < avatar_tick_state["blink_until"]) and avatar_tick_state["winking"]
                patting = now < headpat_state["until"]
                speaking = self._is_speaking
                lip_mouth = self._lip_mouth if speaking else "closed"
                emo = "blush" if patting else ("thinking" if self.thinking else self.personality.emotion.value)
                sp_key = sprite_key_for_emotion(
                    emo,
                    speaking=speaking,
                    mouth=lip_mouth,
                    blinking=blinking,
                    winking=winking,
                    profile=("evil" if is_ev else "normal"),
                )
                avatar_canvas.update_frame(
                    sp_key,
                    speaking=speaking,
                    rms=self._lip_rms,
                    mood=("blush" if patting else emo.strip().casefold()),
                    evil=is_ev,
                    now=now,
                )
                target_border = p.EVIL_GLOW if is_ev else (p.ORCHID if speaking else p.VIOLET)
                if target_border != avatar_tick_state["border"]:
                    avatar_tick_state["border"] = target_border
                    vtuber_card.configure(highlightbackground=target_border)
                vt_title_var.set("😈 EVIL ROOKI" if is_ev else "♟ ROOKI.exe")
                evil_pill_var.set("😈 Evil" if is_ev else "🌸 Normal")
            if self.settings.potato_mode:
                root.after(100 if self._is_speaking else 240, _tick_avatar)
            else:
                root.after(45 if self._is_speaking else 95, _tick_avatar)

        if avatar_canvas is not None:
            root.after(95, _tick_avatar)

        # Chess clock countdown loop (only active for timed games after Move 1)
        def _tick_clock() -> None:
            now = time.monotonic()
            dt = min(0.5, max(0.0, now - self._clock_last_tick))
            self._clock_last_tick = now
            if (
                self.time_control != "unlimited"
                and self.board.move_stack
                and not self.paused
                and not self.board.is_game_over()
                and not self._flagged_winner
                and mode_var.get() == "vs_rooki"
            ):
                if self.board.turn == chess.WHITE:
                    self.white_time = max(0.0, self.white_time - dt)
                    if self.white_time <= 0.0:
                        self._flagged_winner = "Black"
                else:
                    self.black_time = max(0.0, self.black_time - dt)
                    if self.black_time <= 0.0:
                        self._flagged_winner = "White"
                update_clock_labels()
                if self._flagged_winner:
                    rooki_won = (self._flagged_winner == "White") != (self.human_color == chess.WHITE)
                    status_var.set(f"Time out! {self._flagged_winner} wins on time!")
                    self.sfx.play("defeat" if rooki_won else "victory")
                    self._speak(self.personality.game_end("timeout", rooki_won=rooki_won))
                elif self.overlay_state is not None:
                    self.overlay_state.update(
                        white_clock=format_clock(self.white_time),
                        black_clock=format_clock(self.black_time),
                    )
            root.after(200, _tick_clock)

        root.after(200, _tick_clock)

        # Handy keyboard shortcuts (ignored while typing in Ask Rooki input)
        def _on_shortcut(ev) -> None:
            if root.focus_get() == ask_entry:
                return
            ch = (ev.char or "").lower()
            if ch == "h":
                request_hint()
            elif ch == "f":
                flip_board()

        root.bind("<Key>", _on_shortcut)
        root.bind("<Control-z>", lambda _e: undo_move() if root.focus_get() != ask_entry else None)
        root.bind("<Control-n>", lambda _e: new_game())
        root.bind("<Escape>", lambda _e: do_emergency_stop())

        # Optional live stream chat integration (skipped in clean Solo mode!)
        if (
            not self.vision_target_only
            and not self.solo_mode
            and self.settings.chat_enabled
            and self.settings.chat_channel.strip()
        ):
            def _ctx() -> LiveGameContext:
                opening = detect_opening(self.board)
                last_san = ""
                if self.board.move_stack:
                    prev = self.board.copy(stack=True)
                    last_mv = prev.pop()
                    last_san = prev.san(last_mv)
                return LiveGameContext(
                    board=self.board.copy(stack=True),
                    status_text="paused" if self.paused else ("thinking" if self.thinking else "playing practice chess"),
                    eval_text=self.last_eval_text.removeprefix("Eval: ").strip(),
                    opening_name=f"{opening.name} ({opening.eco})" if opening else "",
                    last_move_san=last_san,
                    last_explanation=self.last_explanation,
                    engine_name=self.engine.engine_name if self.engine.is_available else "Local Strategy",
                )

            responder = StreamChatResponder(
                personality=self.personality,
                reply_mode=self.settings.chat_reply_mode,
                get_context=_ctx,
                memory=self.memory,
                viewer_memory_enabled=self.settings.viewer_memory_enabled,
                event_bus=self.event_bus,
                highlights=self.highlights,
                profile_manager=self.profile_manager,
            )

            def _on_chat(msg: ChatMessage) -> str | None:
                if self.move_poll.active:
                    voted = self.move_poll.record_vote(msg.author_id or msg.author, msg.text, self.board)
                    if voted is not None:
                        summary = self.move_poll.summary_text()
                        if self.overlay_state is not None:
                            self.overlay_state.update(poll_text=summary)
                        root.after(0, lambda s=summary: status_var.set("🗳 " + s))
                decision = responder.handle_message(msg)
                if decision.command_action == "pause":
                    self.paused = True
                elif decision.command_action == "resume":
                    self.paused = False
                if decision.should_reply:
                    if self.overlay_state is not None:
                        self.overlay_state.update(chat_highlight=f"@{msg.author}: {msg.text[:110]}")
                    root.after(0, lambda line=decision.reply_text: (commentary_var.set(line), None))
                    if self.settings.chat_speak_replies and decision.speak_text:
                        self._speak(decision.speak_text)
                    return decision.reply_text if self.settings.chat_post_replies else None
                return None

            self.chat_manager = StreamChatManager(
                on_chat=_on_chat,
                on_status=lambda st: root.after(0, lambda s=st: status_var.set(s[:65])),
            )
            try:
                plat = self.settings.chat_platform.strip().casefold()
                if plat == "twitch":
                    self.chat_manager.start_twitch(
                        self.settings.chat_channel,
                        allow_chat_replies=self.settings.chat_post_replies,
                    )
                elif plat == "youtube":
                    self.chat_manager.start_youtube(
                        self.settings.chat_channel,
                        allow_chat_replies=self.settings.chat_post_replies,
                    )
                elif plat == "kick":
                    self.chat_manager.start_kick(
                        self.settings.chat_channel,
                        chatroom_id=self.settings.chat_kick_room_id,
                        allow_chat_replies=self.settings.chat_post_replies,
                    )
            except Exception as exc:
                status_var.set(f"Chat connect error: {exc}")

        def _tick_director() -> None:
            if not root.winfo_exists():
                return
            self.profile_manager.check_expiry()
            if not self.vision_target_only and not self.paused and not self.thinking and not self.emergency_stop.is_triggered:
                self.stream_director.update_state(
                    tts_busy=self._is_speaking,
                    active_poll=self.move_poll.active,
                    profile=self.profile_manager.active_profile,
                )
                decision = self.stream_director.evaluate()
                if decision.submitted:
                    item = self.commentary_scheduler.next_ready(is_speaking=self._is_speaking)
                    if item is not None:
                        commentary_var.set(item.text)
                        self._speak(item.text)
            root.after(2000, _tick_director)

        if not self.vision_target_only:
            root.after(4000, _tick_director)

        def on_close() -> None:
            self.highlights.detach()
            self.avatar_director.detach()
            if self.chat_manager is not None:
                self.chat_manager.stop()
            self.engine.close()
            if self.speech is not None:
                self.speech.close()
            if self.overlay_server is not None:
                try:
                    self.overlay_server.shutdown()
                    self.overlay_server.server_close()
                except Exception:
                    pass
            avatar_sprites.clear()
            piece_sprite_cache.clear()
            root.destroy()

        root.protocol("WM_DELETE_WINDOW", on_close)
        root.mainloop()


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch Rooki's local interactive practice chessboard.")
    parser.add_argument(
        "--vision-target", action="store_true",
        help="Start in clean Vision Target mode for calibrating and testing Rooki's screen vision.",
    )
    parser.add_argument("--solo", action="store_true", help="Clean solo play mode (no OBS overlay or stream chat).")
    parser.add_argument("--stream", action="store_true", help="Stream mode (ensures local OBS overlay server is active).")
    parser.add_argument("--puzzles", action="store_true", help="Start directly in Tactical Chess Puzzle Trainer mode.")
    parser.add_argument("--theme", choices=tuple(THEMES.keys()), help="Board theme name.")
    parser.add_argument("--difficulty", choices=tuple(d.value for d in DifficultyLevel), help="Rooki skill level.")
    parser.add_argument("--clock", choices=tuple(TIME_CONTROLS.keys()), help="Optional chess clock preset.")
    args = parser.parse_args()
    settings = RookiSettings.load()
    if args.theme:
        settings.practice_board_theme = args.theme
    if args.difficulty:
        settings.difficulty = args.difficulty
    if args.clock:
        settings.time_control = args.clock
    app = PracticeBoardApp(
        settings=settings,
        vision_target_only=args.vision_target,
        solo_mode=args.solo,
        force_stream=args.stream,
        start_puzzles=args.puzzles,
    )
    app.run()


if __name__ == "__main__":
    main()
