# Rooki System Architecture (v2.0)

Rooki is a modular Python-first desktop application connected by explicit typed events and fail-closed safety boundaries.

## Subsystems

1. **Core (`src/rooki/core/`)**
   - `event_bus.py`: Thread-safe `EventBus` with 27 canonical `EventKind`s, error-isolated dispatch, and secret-redacted diagnostic history.
   - `state_machine.py`: 8 `OperatingMode`s (`setup`, `observe`, `analysis`, `assisted_play`, `practice_automation`, `stream`, `replay_review`, `development`), 14 `AppState`s, and explicit disabled-button explanations.
   - `settings.py`: Atomic `data/settings.json` persistence (non-secret preferences) + Stockfish/Vosk/profile auto-discovery.

2. **Eyes — Screen Perception**
   - `board_detection.py`: Conservative outer contour detection + internal 8x8 checkerboard periodicity & square-parity verification (`grid_score`) + border-frame snapping.
   - `board_geometry.py`: Single tested coordinate conversion module (`BoardRegion`, `screen_square_to_chess`, `chess_square_to_screen`, orientation-aware `crop_squares`).
   - `piece_recognition.py`: Two-stage background-invariant recognizer:
     1. Local mid-edge background color estimation -> foreground occupancy & legal-move-dot rejection.
     2. Background-subtracted soft silhouette + shift-tolerant NCC (`+/-4px`) + silhouette HOG + eroded foreground-only interior luminance.
     - Strict Move-1 bootstrap validating both 32/32 occupancy and White/Black luminance polarity.
     - Leave-one-out profile evaluation (`evaluate_leave_one_out()`).
   - `legal_moves.py` & `board_tracking.py`: `python-chess` validation with promotion-aware piece-count bounds, home-square castling-right initialization, multi-frame stability, and unique 1-ply / 2-ply recovery.
   - `vision_diagnostics.py`: Sanitized board-only annotated PNG + JSON diagnostic export.

3. **Brain — Chess Intelligence**
   - `stockfish_engine.py`: Thread-safe UCI `StockfishEngine` with crash recovery and perspective-labeled `EngineEvaluation` (`cp_white`, `cp_pov`, `formatted_eval`, `win_chance_white`).
   - `chess_understanding.py`: Built-in ECO opening book, `PositionFacts` (material, hanging pieces, pins, passed pawns, open files, phase), tactical motif detector, and plain-English move explanations.
   - `move_selector.py`: 6 playing styles (`learning`, `casual`, `competitive`, `deep_analysis`, `entertainer`, `challenge`) recording both `engine_best_move` and `selected_move`, falling back seamlessly to `StrategicBrain` / `BeginnerBrain`.
   - `review.py`: Post-game coaching (`review_game_detailed`) using Stockfish or local `StrategicBrain` fallback.

4. **Hands — Interaction & Practice Surface**
   - `mouse_control.py`: Per-monitor DPI-aware Windows coordinate mapping, window usability checks (`IsIconic`/`IsWindow`), drag & click modes, promotion keyboard selection.
   - `move_executor.py`: `ChessBoardController` interface, `LocalBoardController`, and `MoveExecutionStateMachine` enforcing independent post-move verification.
   - `practice_board.py`: Built-in interactive 4-theme Tkinter chessboard (direct play vs Rooki AND permitted Vision Target mode) plus headless OpenCV renderer for automated testing.

5. **Voice, Personality & Memory**
   - `voice.py`: Provider-abstracted `TTSProvider`, interruptible `SpeechOutput` with speaking state, echo-guarded `VoskVoiceListener`, microphone enumeration, and expanded command grammar.
   - `commentary_scheduler.py` & `personality.py`: 10-state emotion model, priority/cooldown/dedupe/staleness scheduler, fact-grounded commentary, and verified Q&A.
   - `memory.py` & `notebook.py`: Additive SQLite store for games, lessons, memories, moments, user-approved preferences, recurring mistake patterns, JSON export, and full wipe controls.

6. **Stage & Control Center**
   - `stream_overlay.py`: Loopback-only HTTP server with custom animated SVG Rooki avatar (`/overlay`, `/avatar`, `/captions`, `/state`).
   - `obs_integration.py`: Optional OBS WebSocket v5 client.
   - `twitch_chat.py`: Moderated, rate-limited, blocklist/mute-capable Twitch EventSub adapter.
   - `app.py`, `floating_controls.py`, `setup_wizard.py`: Tabbed Desktop Control Center, live HUD with E-STOP and Approve Move, and guided setup wizard.

7. **Safety (`src/rooki/safety/`)**
   - `emergency_stop.py`: Independent `EmergencyStopController` + optional `Ctrl+Shift+Esc` global hotkey.
   - `action_guard.py`: Deterministic fail-closed verification of all preconditions prior to any desktop action.
