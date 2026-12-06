# Rooki.exe — v0.4 Piece Recognition & Legal Chess Moves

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

Automatic turn detection, live legal-move overlay integration, mouse control, and voice are upcoming steps.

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

- Live vision captures a selected application window and overlays a manually selected board rectangle. It does not yet draw recognized pieces or legal-move destinations on the live preview, click, drag, or interact with a chess website. The v0.4 recognition and legal-move modules are available as a separate foundation.
- Screen capture can include private information. Select only the intended browser window and save screenshots only when needed.
- Test on a local board first. Any future automated play must respect the chess platform's rules and permissions.
- Rooki's live move chooser remains intentionally weak and does not consult Stockfish.

## Next v0.4 steps

1. Connect calibrated recognition to the live preview and show confidence/uncertain squares.
2. Add click-a-piece legal-destination highlights using the validated python-chess position.
3. Improve automatic turn inference and recognize moves over time.
4. Add safe move execution only in permitted test environments.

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
