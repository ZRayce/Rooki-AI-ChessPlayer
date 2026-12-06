# Rooki.exe — v0.3.2.2 Feedback-Safe Capture & Board Geometry

Rooki is a beginner-style chess streamer prototype for Windows 11. Stockfish remains a *post-game coach*, not the live move chooser.

## What v0.3.2.2 adds

- Detects the OpenCV preview window's actual desktop rectangle on Windows.
- Masks that rectangle directly in each MSS frame before displaying or saving it. This prevents recursive preview feedback even when Windows capture-affinity flags are ignored by the capture backend.
- The preview's former screen area appears as a neutral dark patch in the captured view; move the preview away from the chessboard so it does not cover the board itself.

This replaces the previous display-affinity-only approach, which did not prevent recursion on every Windows capture setup.

## What v0.3.2 adds

- Converts all 64 selected screen cells into algebraic chess-square coordinates.
- Supports both `white-bottom` and `black-bottom` board orientations.
- Labels each square live in the preview; press **O** to flip the coordinate overlay.
- Adds reusable square-cropping and screen/chess coordinate mapping helpers.

This is the geometry/orientation foundation, not yet automatic piece-type recognition. The current overlay orientation is selected manually with **O**; automatic color/side inference and piece recognition are the next step.

## What v0.3.1 adds

- Continuous desktop capture using MSS (default preview target: 12 FPS).
- A live OpenCV window; no blocking ROI selection dialog.
- Click-and-drag board selection while the screen preview keeps updating.
- Live 8x8 grid overlay on the selected board.
- Keyboard controls to reset selection, save a screenshot, or quit.

Piece recognition, automatic board localization, automatic turn detection, mouse control, and voice are upcoming steps.

## Windows 11 setup

```powershell
py -3.12 -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install --upgrade pip
pip install -e .
```

If activation is blocked in this terminal:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\\.venv\\Scripts\\Activate.ps1
```

## Try live vision

1. Open a chessboard on screen (a local/offline board is ideal for the first test).
2. Keep the full board visible.
3. Run `python -m rooki.vision`.
4. In the live preview, click and drag around the complete 8x8 board.
5. Check that the green grid aligns with the squares.

Controls:
- **O** — toggle coordinate orientation between White-at-bottom and Black-at-bottom.
- **Q** or **ESC** — close the preview.
- **R** — clear the board selection.
- **S** — save the current feedback-masked screen frame to `data\\rooki-screen-capture.png`.

Optional:
```powershell
python -m rooki.vision --monitor 2 --fps 15
python -m rooki.vision --screenshot data\\test-capture.png
```

MSS monitor indices start at 1 for the first physical monitor; index 0 is the combined virtual desktop. Use a normal Windows desktop session with GUI support.

## Existing chess player

Set your Stockfish path before launching the console game:
```powershell
$env:STOCKFISH_PATH = "C:\\Tools\\Stockfish\\stockfish-windows-x86-64-avx2.exe"
python -m rooki
```

## Important boundaries

- Live vision currently captures and overlays a manually selected rectangle. It does not identify pieces, infer legal moves, click, drag, or interact with a chess website.
- Screen capture can include private information. Close sensitive windows and save screenshots only when needed.
- Test on a local board first. Any future automated play must respect the chess platform's rules and permissions.
- Rooki's live move chooser remains intentionally weak and does not consult Stockfish.

## Next v0.3 steps

1. Add automatic piece recognition and infer board orientation / whose turn from the observed position.
2. Synchronize the recognized position with python-chess.
3. Add guarded mouse control with explicit pause/stop and move verification.
4. Add wake-word ("Hey Rooki") and F2 push-to-talk voice input.
5. Add local speech output, game commands, and session corrections.
6. Add a central safety controller and manual override.

## Troubleshooting

- Missing `cv2` or `mss`: activate `.venv` and run `pip install -e .`.
- Capture feels slow: lower the rate with `--fps 8`.
- Stockfish not found: check `$env:STOCKFISH_PATH`.
- Never commit Twitch tokens, API keys, private screenshots, or local database files.
