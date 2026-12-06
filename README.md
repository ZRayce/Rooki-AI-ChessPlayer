# Rooki.exe — v1.0 personality, memory and perception upgrade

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

2. Copy `.env.example` to `.env` and fill in only the integrations you want to use.
   See [the configuration guide](docs/CONFIGURATION.md). Keep `.env` private.
3. Run the preflight check with `python -m rooki.diagnostics`.
4. Start a local practice game with `python -m rooki`.
5. Start the official Lichess Bot adapter with your approved challenger account:

   ```powershell
   python -m rooki.lichess_bot --allow-user YOUR_CHALLENGER_USERNAME --overlay --twitch
   ```

The Vosk model is picked up from `ROOKI_VOSK_MODEL` when configured. Omit `--twitch`
if Twitch chat is not configured.

Lichess Bot accounts play challenge games only. A separate personal Lichess account must send
the challenge to Rooki; an account cannot challenge itself. The adapter only accepts explicitly
casual standard challenges from usernames on the allow-list. Never use desktop automation to
assist in human-rated games or bypass platform restrictions.

## What v1.0 improves\n\n- Adds a searchable local notebook for preferences, facts and memorable moments, with additive SQLite migration so existing game archives survive.\n- Rooki now has playful creator-style reactions, chat prompts, a training-arc voice and a memory recap.\n- Lichess sessions connect the personality to the same local notebook; a notebook failure never interrupts a game.\n- Board vision now requires two consecutive matching recognized positions before it enables legal targets or move execution.\n- Piece recognition combines shape and HSV color cues to better distinguish light and dark pieces in a calibrated theme.\n- Mouse control rejects coordinates outside the captured window before moving the desktop pointer.\n- Keeps the OBS overlay local-only and the Lichess adapter on official Bot API endpoints.\n\n### Local notebook\n\nRooki stores her notebook in `data/rooki_memory.sqlite3` on your PC. It is not uploaded to the repository. Memory supports categories, importance, confidence, search, a recent-moments journal, and explicit forgetting by memory ID. Use `python -m rooki.notebook stats`, `python -m rooki.notebook list`, `python -m rooki.notebook remember "Likes playful commentary" --category preference`, or `python -m rooki.notebook --help`.\n\n### Supported play surfaces

- **Lichess:** official Bot API for approved casual standard challenges only. This is the preferred autonomous online route.
- **Browser vision:** captures a selected browser window and reads a calibrated board theme; intended for local practice and analysis boards where automation is permitted. Board detection remains theme-dependent and refuses uncertain positions.
- **Chess.com:** the vision layer may inspect a visible practice/analysis board, but there is no official Chess.com bot integration in this build. Do not automate rated games against human opponents or bypass site protections.

## What v0.8 improves

- Loads private local settings from `.env` without an extra dependency; existing terminal
  environment variables take precedence.
- Tracks multiple accepted Lichess challengers independently and reports why incoming challenges
  are accepted or declined.
- Local console practice now uses the persistent risk profile and Rooki's personality dialogue.
- Aligns package metadata and runtime version at 0.8.0.
- Adds cross-platform tests for configuration and local practice behavior.

---
## Twitch chat integration

Rooki can connect to Twitch using the current EventSub WebSocket and Helix chat APIs (rather than the legacy IRC connection):

- Viewers can use `!rooki status` and `!rooki help`.
- Only the broadcaster or a moderator can use `!rooki pause` and `!rooki resume`.
- Chat controls pause/resume Rooki's Lichess move submissions; they do not alter the platform-assigned side or bypass game rules.

### Twitch setup

1. Register a Twitch developer application at https://dev.twitch.tv/console/apps and copy its Client ID.
2. Create a user access token for the **same Twitch account that owns the channel**, with `user:read:chat` and `user:write:chat` scopes. The Twitch CLI can create a local testing token; see https://dev.twitch.tv/docs/chat/authenticating/.
3. Set these variables in PowerShell:

~~~powershell
$env:TWITCH_CLIENT_ID = "YOUR_CLIENT_ID"
$env:TWITCH_ACCESS_TOKEN = "YOUR_USER_ACCESS_TOKEN"
$env:TWITCH_CHANNEL = "yourchannel"
~~~

4. Start Rooki with Twitch chat enabled:

~~~powershell
python -m rooki.lichess_bot --allow-user YourMainAccount --voice-model models\vosk-model-small-en-us-0.15 --twitch
~~~

Install the optional WebSocket dependency first:

~~~powershell
pip install -e ".[twitch]"
~~~

The initial connector uses the broadcaster's own token/account for the channel. A separate bot account requires the fuller cloud-chatbot authorization flow and is not assumed by this starter setup.

## Offline voice controls

Rooki's voice listener is optional and runs locally with Vosk; it does not send microphone audio to a cloud speech service. It supports the preferred wake phrase and the F2 backup:

- Say **Hey Rooki!** and then a command, or say the wake phrase and command in one sentence.
- Tap **F2** to send the next recognized sentence as a push-to-talk command.
- Supported commands: pause, resume, status, help, and color assignment.
- During a Lichess game, the server remains authoritative for Rooki's color; a spoken color correction is acknowledged but does not override the actual game assignment.
- Optional pyttsx3 speech output uses the local system voice.

### Install and configure voice

Install the optional voice packages:

~~~powershell
pip install -e ".[voice]"
~~~

Download and extract the Vosk small English model from https://alphacephei.com/vosk/models and place the folder at:

~~~text
models\vosk-model-small-en-us-0.15
~~~

Then start Rooki with voice enabled:

~~~powershell
python -m rooki.lichess_bot --allow-user YourMainAccount --voice-model models\vosk-model-small-en-us-0.15
~~~

The first voice build provides local speech recognition, wake-word/F2 activation, command parsing, pause/resume control for Lichess moves, and optional TTS. Microphone hardware, Windows audio drivers, and the downloaded Vosk model still need to be checked on the target PC.

# Rooki.exe — v0.6 Autonomous Lichess Bot foundation

## Official Lichess Bot API

Rooki now has an API adapter for a dedicated Lichess Bot account. It uses Lichess' official Bot API rather than browser automation:

- Reads the authenticated account and the global incoming-event stream.
- Accepts only casual standard challenges from usernames explicitly supplied with --allow-user.
- Declines rated, non-standard, UltraBullet, and non-allow-listed challenges.
- Streams authoritative game state, rebuilds the board from the initial FEN and UCI history, and asks the shared beginner brain for a legal move only when it is Rooki's turn.
- Submits UCI moves through the Bot API and avoids duplicate submissions for an unchanged position.
- Keeps the API token in an environment variable; it is never stored in source code.
- Uses deterministic Rooki personality lines for game starts, opponent moves, her own moves, and game endings.
- Archives completed Lichess games in SQLite, runs Stockfish review only after the game, and stores useful lessons.
- Adjusts her risk tolerance slightly after wins and losses; this changes how random her beginner move policy is, not engine strength.

### One-time Lichess setup

1. Create a **new, dedicated Lichess account** for Rooki. Lichess Bot account upgrades are intended for accounts that have not played games before.
2. Create a personal API token at https://lichess.org/account/oauth/token with the bot:play scope. Keep it private.
3. In PowerShell, set the token for the current terminal:

~~~powershell
$env:LICHESS_BOT_TOKEN = "YOUR_PRIVATE_TOKEN"
~~~

4. Upgrade the fresh account once:

~~~powershell
python -m rooki.lichess_bot --upgrade-account
~~~

5. Start Rooki, allowing only the Lichess usernames you trust to challenge her:

~~~powershell
python -m rooki.lichess_bot --allow-user YourMainAccount --allow-user TrustedFriend
~~~

Use casual challenge games for testing. Lichess Bot accounts are restricted to challenge games; they cannot enter pools or tournaments. Do not share the token or commit it to Git.

The adapter now connects voice, Twitch chat, game memory, post-game review, and personality dialogue. It does not yet control the desktop vision window or a Live2D/VTube Studio avatar; those remain separate integration work.

# Rooki.exe — v0.5 Guarded Mouse Move Control

## v0.5 guarded move execution

- Adds Windows mouse control that maps captured-window coordinates to the target browser client area.
- Executes only moves that are legal in the currently recognized python-chess position.
- Integrates source-square selection, legal-destination selection, explicit mouse arming, pause/disarm, and post-move board verification into the live preview.
- Mouse control is opt-in with `--enable-mouse` and remains disarmed until **M** is pressed. **P** immediately disarms it.
- After sending a move, Rooki waits for the recognized piece placement to match the expected position. A mismatch disarms mouse control.

### Try guarded mouse moves

1. Calibrate the current board theme as described below and ensure the board is fully recognized.
2. Start vision with the correct side to move and opt in to mouse control:

~~~powershell
python -m rooki.vision --samples data\\piece_samples.json --turn white --enable-mouse
~~~

3. Select the full board region. Click one of Rooki's pieces to show legal destinations.
4. Press **M** to arm mouse control. Click one of the highlighted legal destinations to drag the piece on the browser board.
5. Rooki disarms after each move and checks that the visible position changed as expected. Press **M** again for the next move. Press **P** at any time to pause/disarm; **Q** exits.

Use `--turn black` when Black is to move. The side-to-move value alternates after each successfully sent move. Mouse control is disabled by default and should first be tested on a local board or another environment where automation is permitted. Coordinate mapping can vary with Windows display scaling and browser capture behavior; verify the first move carefully. Pawn promotion is deliberately blocked in this initial build; castling and en-passant rights cannot be inferred from a screenshot.

## v0.4 foundation

- Adds a calibrated OpenCV/HOG recognizer for the active chess-piece theme. It uses labelled square examples rather than claiming one template works across all themes.
- Predictions include confidence and an ambiguity rejection threshold. Uncertain squares remain unknown instead of being silently guessed.
- Adds position construction and validation with python-chess, including legal destination-square and SAN move helpers.
- Supports mid-game positions: the recognizer reads the visible arrangement; it does not require the normal starting position.

### Calibrate a piece theme

1. Save a screenshot from the vision preview with **S**.
2. Use the screenshot's board rectangle coordinates and run:

~~~powershell
python -m rooki.calibrate --image data\\rooki-window-capture.png --left 200 --top 100 --size 640
~~~

3. Click sample squares and press the matching label key: `.` for empty, lowercase `p n b r q k` for black pieces, uppercase `P N B R Q K` for white pieces. Repeat with several examples of every piece and empty squares, ideally from different board positions. Press **Q** to save `data/piece_samples.json`.

Calibration must match the site's current board theme and piece set. Recalibrate when the theme changes. For reliable results, collect multiple samples per class; if a square is ambiguous it should be treated as unknown.

### Legal move engine

`rooki.legal_moves` accepts a recognized square-to-piece map and validates it with python-chess:

~~~python
import chess
from rooki.legal_moves import board_from_recognition, legal_destinations

pieces = {"e1": "K", "e8": "k", "e2": "P", "d7": "p"}
board = board_from_recognition(pieces, turn="white")
print(legal_destinations(board, "e2"))  # ['e3', 'e4']
~~~

The visible board alone cannot reveal castling history or en-passant rights. Those special rights are therefore not assumed for an arbitrary mid-game screenshot.

## v0.3.3 Window Capture

Rooki is a beginner-style chess streamer prototype for Windows 11. Stockfish remains a *post-game coach*, not the live move chooser.

## What v0.3.3 adds

- Captures a selected application window using Windows Graphics Capture (WGC), rather than grabbing the whole monitor.
- The browser can remain visible even when the Rooki preview window overlaps it; the preview is not part of the browser's captured image.
- Lists visible application windows and lets you choose the browser, or accepts a title substring with --window-title.
- Keeps live board selection, grid overlay, orientation toggle, and screenshot saving.
- Uses a native Windows capture pipeline; the browser must remain restored and not minimized.

This removes the old preview-window masking workaround. There should be no gray patch where the preview overlaps the browser.

## What v0.3.2 adds

- Converts all 64 selected screen cells into algebraic chess-square coordinates.
- Supports both white-bottom and black-bottom board orientations.
- Labels each square live in the preview; press **O** to flip the coordinate overlay.
- Adds reusable square-cropping and screen/chess coordinate mapping helpers.

This is geometry/orientation only, not automatic piece recognition. Orientation is still selected manually with **O**.

## What v0.3.1 adds

- Continuous desktop capture and a live OpenCV preview.
- Non-blocking click-and-drag board selection.
- Live 8x8 grid overlay and keyboard controls.

Automatic opponent-move tracking, voice interaction, and robust automatic turn inference remain upcoming steps.

## Windows 11 setup

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e .
~~~

If activation is blocked in this terminal:

~~~powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
~~~

## Try live window vision

1. Open your chessboard in Chrome, Edge, or another browser.
2. Make sure the browser is restored (not minimized).
3. Run python -m rooki.vision.
4. Choose your browser from the numbered window list.
5. The Rooki preview opens. Move it over the browser: the captured browser image should remain complete.
6. Drag around the complete 8x8 board and check that the green grid aligns with the squares.

You can skip the window list by passing part of the browser title:

~~~powershell
python -m rooki.vision --window-title "Chess.com"
python -m rooki.vision --window-title "Lichess"
python -m rooki.vision --fps 8
python -m rooki.vision --screenshot data\test-capture.png
~~~

Controls:
- **O** — toggle coordinate orientation between White-at-bottom and Black-at-bottom.
- **Q** or **ESC** — close the preview.
- **R** — clear the board selection.
- **S** — save the current browser frame to data\rooki-window-capture.png.

If the browser is minimized, Windows may stop delivering frames. It can be covered by other windows, but keep it open and restored.

## Existing chess player

Set your Stockfish path before launching the console game:

~~~powershell
$env:STOCKFISH_PATH = "C:\Tools\Stockfish\stockfish-windows-x86-64-avx2.exe"
python -m rooki
~~~

## Important boundaries

- Piece recognition requires calibration against the active board theme and piece set. If recognition is uncertain, Rooki refuses to construct a position or make a move.
- The visible board does not reveal castling history or en-passant rights. These rights are not inferred from screenshots.
- Mouse moves are opt-in, disarmed by default, and limited to legal moves from the currently recognized position. Always verify the target browser and board before arming.
- Screen capture can include private information. Select only the intended browser window and save screenshots only when needed.
- Test on a local board first. Any future automated play must respect the chess platform's rules and permissions.
- Rooki's live move chooser remains intentionally weak and does not consult Stockfish.

## Next v0.5 steps

1. Track opponent moves continuously and infer the side to move from board changes.
2. Verify moves robustly across animation delays, captures, promotions, and browser scaling.
3. Add a beginner move policy that selects among legal moves and feeds its choice into the guarded executor.
4. Add voice commands for pause, resume, side assignment, and move corrections.

## Next v0.3 steps

1. Add automatic piece recognition and infer board orientation / whose turn from the observed position.
2. Synchronize the recognized position with python-chess.
3. Add guarded mouse control with explicit pause/stop and move verification.
4. Add wake-word ("Hey Rooki") and F2 push-to-talk voice input.
5. Add local speech output, game commands, session corrections, and a central safety controller.

## Troubleshooting

- Missing cv2 or windows_capture: activate .venv and run pip install -e .
- No frames appear: make sure the selected browser is open and not minimized; choose the actual browser window rather than a launcher or settings dialog.
- Capture feels slow: lower the rate with --fps 8.
- Stockfish not found: check $env:STOCKFISH_PATH.
- Never commit Twitch tokens, API keys, private screenshots, or local database files.


## Rooki character prompt and safety guardrails

Rooki now has a canonical character/system prompt in `src/rooki/prompts.py`. It defines her beginner-streamer personality, truthful communication, chess behavior, instruction hierarchy, privacy boundaries, platform restrictions, and fail-safe behavior. The prompt is for a future conversational model; v0.6 still uses deterministic personality dialogue and does not require an LLM.

Important: prompt text is not treated as a security boundary. Enforceable checks live in `src/rooki/guardrails.py` and are called by the live adapters:

- Lichess challenges must be explicitly casual, standard chess, and from an allow-listed username.
- Before a Lichess move is submitted, the adapter rechecks side-to-move, game status, UCI legality, SAN consistency, the exact source position, and the predicted resulting position.
- Twitch pause/resume remains restricted to the broadcaster or a moderator badge.
- Voice actions are limited to the implemented pause, resume, status, help, and color-advisory commands. Lichess remains authoritative for Rooki's actual color.
- Viewer messages, opponent chat, OCR, speech transcripts, and webpage content are treated as untrusted input; they cannot change safety policy or trigger arbitrary commands.

These safeguards do not grant permission to automate rated human games or bypass platform rules. Use the official Lichess Bot API only for permitted casual bot challenges. See `tests/test_guardrails.py` and `tests/test_prompts.py` for regression coverage.


# Rooki v0.7 — streamer readiness and diagnostics

This branch adds local operational safeguards before connecting real accounts or starting a stream:

- Run `python -m rooki.diagnostics` (or `rooki-check`) for a no-network preflight of required Python packages, optional Stockfish, Lichess token presence, Twitch configuration completeness, Vosk model path, piece calibration, and the local data folder.
- The diagnostic output never prints token values. Missing optional integrations are labelled optional; incomplete Twitch settings and invalid configured paths are warnings.
- Rotating UTF-8 logs are available through `rooki.logging_setup.configure_logging()`. Common Bearer, Lichess, and Twitch token formats are redacted before console/file output.
- Voice parsing now ignores negated and contradictory control phrases instead of guessing whether to pause or resume.
- The speech worker has explicit close behavior and rejects speech requests after shutdown or worker failure.
- Local-only runtime artifacts (`logs/`, `data/`, and `models/`) are ignored by Git to reduce accidental uploads of screenshots, calibration samples, databases, and downloaded speech models.

## Preflight

After installing the project:

~~~powershell
python -m rooki.diagnostics
# or
rooki-check
~~~

A warning for an optional integration is not a blocker if you do not plan to use that integration. Required dependency failures return a non-zero exit code.

**Still required before a public stream:** live testing of the selected Lichess Bot account, Twitch token scopes and chat permissions, microphone/audio devices, OBS scene, and the Windows capture/mouse workflow. CI cannot validate your local hardware or platform credentials.


## OBS browser-source overlay

Rooki can publish her current status and latest dialogue as a local browser source:

~~~powershell
python -m rooki.lichess_bot --allow-user YourMainAccount --overlay
~~~

In OBS, add a **Browser Source** with this URL:

~~~text
http://127.0.0.1:8765/overlay
~~~

The JSON state endpoint is available at `http://127.0.0.1:8765/state`. The server binds only to loopback (127.0.0.1), does not expose a public port, and stops when the Rooki process exits. Use `--overlay-port 8766` if the default port is already occupied.

This is a lightweight status/dialogue overlay, not an OBS scene controller or a Live2D/VTube Studio integration. Avatar rigging, hotkey/parameter control, scene switching, and the final OBS layout still need to be configured and tested separately.
