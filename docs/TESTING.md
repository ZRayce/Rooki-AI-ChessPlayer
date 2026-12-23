# Testing & Quality Assurance

## Running Tests Locally

```powershell
# Using unittest (works with base venv — no extra test plugins needed)
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Using pytest (matches GitHub Actions CI)
.\.venv\Scripts\python.exe -m pytest -v

# Offline end-to-end chess -> personality -> OBS overlay -> checkpoint smoke test
.\.venv\Scripts\python.exe -m rooki.stream_smoke

# Local preflight checks
.\.venv\Scripts\python.exe -m rooki.diagnostics
```

## Automated Coverage Layers
- **Core & Safety (`test_core_and_safety.py`, `test_guardrails.py`, `test_recovery.py`):** Event bus secret redaction & isolation, operating modes & state machine, emergency stop latch, every `ActionGuard` precondition, settings round-trip, atomic checkpoints, watchdogs, reconnect backoff.
- **Eyes (`test_board_detection.py`, `test_board_geometry.py`, `test_piece_recognition_color.py`, `test_board_tracking.py`, `test_legal_moves.py`, `test_vision_pipeline_e2e.py`):** Grid-verified board detection (and non-board panel rejection), coordinate round-trips, multi-theme (`classic`, `wood`, `ocean`, `midnight`) x dual-orientation (`white-bottom`, `black-bottom`) full-game recognition including captures, castling, en passant, promotions, last-move highlights, legal-move dots, inverted-bootstrap rejection, promotion-aware piece-count validation, leave-one-out calibration metrics, and diagnostic export.
- **Brain (`test_chess_intelligence.py`, `test_strategy.py`, `test_autonomous.py`, `test_screen_player.py`):** Stockfish UCI lifecycle + crash recovery + normalized perspective evaluations, ECO opening recognition, tactical motifs (forks, pins, hanging pieces, checks), plain-English move explanations, all 6 playing styles, and local-fallback post-game coaching review.
- **Hands (`test_hands_and_stage.py`, `test_mouse_control.py`, `test_promotion_input.py`):** Full `MoveExecutionStateMachine` practice game, verification timeout/mismatch failure handling, emergency stop abort, illegal move refusal, out-of-window coordinate rejection, and promotion key handling.
- **Voice, Personality, Memory & Stage (`test_voice.py`, `test_personality.py`, `test_memory.py`, `test_archive.py`, `test_stream_overlay.py`, `test_twitch_chat.py`, `test_hands_and_stage.py`):** Expanded voice command parsing, negation/conflict refusal, TTS provider abstraction, commentary priority/dedupe/expiry scheduler, emotion states, verified Q&A, memory preferences/patterns/export/wipe, OBS overlay endpoints (`/overlay`, `/avatar`, `/captions`, `/state`), OBS WebSocket v5 auth, and Twitch chat rate-limiting/moderation.

## Hardware-Specific Checks (Manual on Windows)
CI and headless unit tests do not substitute for live Windows validation of:
1. Windows Graphics Capture (WGC) on a real browser or `rooki-play --vision-target` window across DPI scaling levels.
2. Physical microphone audio capture through Vosk and speaker playback through Windows SAPI (`pyttsx3`).
3. Real cursor drag/click execution on a permitted local practice board (`rooki-play --vision-target`).
4. Live OBS Studio Browser Source rendering (`http://127.0.0.1:8765/overlay` and `/avatar`).
