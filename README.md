# Rooki.exe — v1.4 vision reliability and floating desktop companion

> Every move is a lesson. Every loss is a level up.

Rooki is a beginner-style chess streamer project with a deliberately imperfect live move policy,
a post-game Stockfish coach, desktop board vision, offline voice, Twitch chat controls,
persistent memory, and a local OBS overlay.

## Quick setup

1. Install the project in a Windows PowerShell virtual environment:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   pip install -e ".[voice,twitch]"
   ```

2. Run `python -m rooki.diagnostics` and make sure the Windows capture and mouse dependencies are available.
3. Start screen vision with `python -m rooki.vision` and choose your browser window. Rooki now attempts conservative automatic board detection; drag a rectangle manually if it cannot find the board or needs correction.
4. Press **S** to save a board screenshot. On exit, note the printed board left/top/size values.
5. Calibrate the visible board theme with the screenshot coordinates:

   ```powershell
   python -m rooki.calibrate --image data/rooki-window-capture.png --left LEFT --top TOP --size SIZE
   ```

   Click examples of every piece and empty squares, then press the matching label key:
   `.` empty, lowercase letters black, uppercase letters white. The calibrator reports
   per-symbol sample counts and missing labels as you go; aim for at least three varied
   examples per symbol across the current theme, then press **ESC** to save.
6. Start autonomous screen play on a permitted local practice/analysis board:

   ```powershell
   python -m rooki.vision --samples data/piece_samples.json --auto-play --play-as top
   ```

   Rooki assumes the human is at the bottom and plays the top side by default. Use
   `--play-as bottom`, `--play-as white` or `--play-as black` to change her side.
   Press **P** to pause, **U** to resume, **T** to reset/re-sync, and **Q** to quit.
   The first observed position defaults to White to move; use `--turn black` if
   the board is already at a position where Black is to move. Use `--no-auto-detect`\n   to disable automatic localization. Repeat `--samples` to combine multiple theme profiles,\n   for example `--samples data/theme-a.json --samples data/theme-b.json`.\n   Rooki checkpoints the recognized practice position to `data/rooki_session.json`;\n   stale screen capture pauses mouse/auto-play controls. Promotion selection sends the\n   corresponding q/r/b/n key and still requires visual move verification.

## Live voice and personality

Install the optional local voice dependencies:

```powershell
pip install -e ".[voice]"
```

Start Rooki with spoken commentary:

```powershell
python -m rooki.vision --window-title "Brave" --floating-controls --hide-preview --samples data/piece_samples.json --auto-play --play-as top --voice
```

Add offline voice commands with `--voice-listen` and an extracted Vosk English model:

```powershell
python -m rooki.vision --window-title "Brave" --floating-controls --hide-preview --samples data/piece_samples.json --auto-play --play-as top --voice --voice-listen --voice-model data/vosk-model-small-en-us-0.15
```

Say "Hey Rooki" or press F2, then say pause, resume, status, help, or "I am white/black". Voice input and output run locally. Spoken dialogue reacts to game start and Rooki's moves; mood changes adjust speech pacing. Without `--voice`, personality lines still appear in the terminal.

## v1.0 voice, personality and memory

- TTS uses installed system voices locally; no cloud TTS provider or per-character fee.
- Automatic voice selection prefers feminine-sounding Windows voices such as Zira/Jenny when installed.
- Tune `ROOKI_TTS_VOICE`, `ROOKI_TTS_RATE` and `ROOKI_TTS_VOLUME` in `.env`.
- Vosk speech recognition is also local/offline.
- Routine personality dialogue is deterministic and makes no LLM API calls.
- Expressive mood reactions drive local TTS pacing and the animated OBS avatar: excited captures, dramatic checks, smug castling, heartbreak on losses, and crown-worthy wins.
- Optional future LLM settings default to disabled, temperature 0.85 and a 120-token output cap.
  Temperature affects text-generation randomness, not TTS pitch.

See [configuration](docs/CONFIGURATION.md) for voice and cost details.

## Platform and play boundaries

Rooki's primary play path is screen vision and local mouse control; no Lichess or Chess.com API is required. Use only local practice/analysis boards or environments where automation is explicitly permitted. Never automate rated human games or bypass platform protections.

## Move-quality analysis (v1.3 work in progress)

Rooki's local strategy can compare a legal move with the best move found by the
same bounded search. This is intended for coaching and post-game review; the
centipawn thresholds are practical labels, not a promise of engine-grade analysis.

```python
import chess
from rooki.strategy import StrategicBrain

board = chess.Board()
move = chess.Move.from_uci("e2e4")
report = StrategicBrain(depth=2).analyze_move(board, move)
print(report.severity, report.centipawn_loss, report.best_move_uci)
```

The analysis is read-only: it does not change the supplied board. It rejects
illegal moves and lets callers tune the inaccuracy, mistake and blunder thresholds.

## v1.2 reliability and strategy upgrades\n\n- Automatic board localization looks for a large, near-square board boundary and keeps manual drag selection as a fallback. It is conservative and may need manual correction on unusual layouts.\n- Multiple calibration JSON profiles can be combined with repeated `--samples` flags to cover more than one piece set/theme. Add labelled examples for each theme; this is not universal zero-shot recognition.\n- The autonomous player now defaults to a bounded alpha-beta strategy with material, piece activity, pawn advancement, king safety and tactical lookahead. Stockfish remains the stronger post-game coach.\n- Board tracking can recover a unique two-ply missed transition; ambiguous or longer gaps still stop for manual re-sync.\n- Promotion moves use the matching q/r/b/n keyboard input after the drag. This depends on the chess UI accepting keyboard promotion; the board verifier remains authoritative and pauses if the resulting position cannot be confirmed.\n- Session checkpoints are atomically saved locally and validated by replaying legal move history. A stale-frame watchdog pauses controls rather than continuing blindly.\n- Run `python -m rooki.stream_smoke` for an offline chess → personality → OBS overlay → checkpoint smoke test. This does not contact Twitch or any chess website.\n\n## What v1.0 improves

- Adds a searchable local notebook for preferences, facts and memorable moments, with additive SQLite migration so existing game archives survive.
- Rooki now has playful creator-style reactions, chat prompts, a training-arc voice and a memory recap.
- Lichess sessions connect the personality to the same local notebook; a notebook failure never interrupts a game.
- Board vision requires two consecutive matching recognized positions, infers turns from legal one-move transitions, and now supports autonomous mouse play on the assigned side.
- Piece recognition combines shape and HSV color cues to better distinguish light and dark pieces in a calibrated theme.
- Mouse control rejects coordinates outside the captured window before moving the desktop pointer.
- Keeps the OBS overlay local-only and the Lichess adapter on official Bot API endpoints.

### Local notebook

Rooki stores her notebook in `data/rooki_memory.sqlite3` on your PC. It is not uploaded to the repository. Memory supports categories, importance, confidence, search, a recent-moments journal, and explicit forgetting by memory ID. Use `python -m rooki.notebook stats`, `python -m rooki.notebook list`, `python -m rooki.notebook remember "Likes playful commentary" --category preference`, or `python -m rooki.notebook --help`.

## Supported play surfaces

- **Screen-first play:** reads the selected browser window, recognizes a calibrated board theme, validates legal moves, and uses guarded mouse drags. It is the primary route; no chess-site API is involved.
- **Lichess:** the old official Bot API adapter remains optional, but is no longer the primary gameplay path.
- **Browser vision:** captures a selected browser window and reads a calibrated board theme; intended for local practice and analysis boards where automation is permitted. Automatic board localization is conservative; piece recognition still requires labelled calibration profiles and refuses uncertain positions.
- **Chess.com:** use vision only on practice/analysis boards where automation is permitted. Do not automate rated human games or bypass site protections.

## Twitch chat integration

Rooki can connect to Twitch using EventSub WebSocket and Helix chat APIs:
- Viewers can use `!rooki status` and `!rooki help`.
- Only the broadcaster or a moderator can use `!rooki pause` and `!rooki resume`.

Install the optional WebSocket dependency with `pip install -e ".[twitch]"`. Keep Twitch tokens private.

## Safety and privacy

- Piece recognition requires calibration against the active board theme and refuses uncertain positions.
- Mouse moves are opt-in, disarmed by default, and limited to legal moves from the currently recognized position.
- Screen capture can include private information. Select only the intended browser window.
- Never commit Twitch tokens, API keys, private screenshots, or local database files.


For supervised reconnect during an allowed practice session, launch with a stable window-title substring, for example:

```powershell
python -m rooki.vision --window-title "Chrome" --samples data/piece_samples.json --auto-play --play-as top --reconnect
```

Rooki retries capture with a 1, 2, 4... second backoff capped at 30 seconds. Reconnection restores the saved legal history only when the visible placement, requested side-to-move, and selected window title match. A mismatch starts a fresh tracked position and requires normal synchronization checks.


## v1.4 vision reliability and live companion

Start Rooki with a small always-on-top control panel and keep the large OpenCV
preview hidden while window capture continues in the background:

```powershell
python -m rooki.vision --window-title "Brave" --floating-controls --hide-preview
```

The floating panel provides **Start Game**, **Pause**, **Resume**, **Preview**, **Flip**, and
**Stop**. It displays board status, the last detected opponent move, Rooki's move,
commentary, microphone/listener status, and recent move history. The Preview button
shows or hides the large diagnostic view without stopping Windows Graphics Capture.
The diagnostic preview now shows uncertain top-class alternatives and classifier
distance/margin values; these are similarity diagnostics, not calibrated probabilities.
The recognizer is intentionally more conservative and rejects ambiguous predictions.
Square crops carry algebraic coordinates for the selected board orientation.

For a fresh local practice board that is visibly at the standard starting
position, Rooki can bootstrap a piece-theme profile without the manual
calibration clicks:

```powershell
python -m rooki.vision --window-title "Brave" --floating-controls --hide-preview --bootstrap-start --orientation white-bottom --auto-play --play-as top
```

Use `--orientation black-bottom` if the board is flipped. The orientation must
be correct **before** bootstrap. This bootstrap is only valid when all 64
squares show the standard initial chess position; it is not a general
mid-game/zero-shot piece recognizer. Rooki saves the generated theme profile to
`data/piece_samples_autostart.json` for later sessions. For games already in
progress, use a previously calibrated theme profile or a matching saved
profile. Uncertain recognition still blocks moves.

Use this only on local practice/analysis boards or environments where
automation is explicitly permitted—never rated human games.


## Engineering review

See [docs/CLAUDE_REVIEW_BRIEF.md](docs/CLAUDE_REVIEW_BRIEF.md) for a focused whole-project review request covering vision false positives, move inference, Windows capture, voice, tests, and the next reliability roadmap.
