# Rooki.exe — v0.3 Vision Foundation

Rooki is a beginner-style chess streamer prototype for Windows 11. The goal is to let her play imperfectly, save her games, then use Stockfish as a *post-game coach* to identify mistakes. Stockfish is not used to choose her live moves.

## What v0.3 adds so far

- Desktop capture using MSS.
- Manual chessboard-region calibration using OpenCV.
- 8x8 grid preview to verify the selected board area.
- Pixel-center helper for mapping board squares to screen coordinates.
- Screenshot saving for debugging.

This is the first, deliberately limited slice of v0.3. Piece recognition, automatic board localization, orientation/turn detection, mouse control, voice, and the safety controller are not implemented yet.

## Windows 11 setup

Install Python 3.12+ from https://www.python.org/downloads/windows/ and check **Add python.exe to PATH** in the installer.

Open PowerShell in this folder:

```powershell
py -3.12 -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install --upgrade pip
pip install -e .
```

If PowerShell blocks activation for this terminal only:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\\.venv\\Scripts\\Activate.ps1
```

## Try the vision foundation

1. Open a chessboard on screen (a local/offline board is ideal for the first test).
2. Keep the whole board visible and unobstructed.
3. Run:

```powershell
python -m rooki.vision
```

4. Drag a rectangle around the complete 8x8 board and press ENTER.
5. Inspect the green grid overlay. Press Q or ESC to close it.

To capture and save a screenshot as well:

```powershell
python -m rooki.vision --screenshot data\\screen-capture.png
```

MSS monitor indices start at 1 for the first physical monitor; index 0 is the combined virtual desktop. If you use multiple monitors, try `--monitor 2`, etc.

## Existing v0.2 chess player

Set the full path to your Stockfish executable in PowerShell before launching:

```powershell
$env:STOCKFISH_PATH = "C:\\Tools\\Stockfish\\stockfish-windows-x86-64-avx2.exe"
python -m rooki
```

Use the exact `.exe` filename you downloaded. If that build does not run on your CPU, choose a more compatible Windows build from the official download page (avoid assuming AVX2 support).

## Important boundaries

- This vision step only captures and previews. It does not click, drag, submit moves, or interact with a chess website.
- Test screen capture on a local board first and avoid capturing private windows or sensitive information.
- Any future automated play must respect the chess platform's rules and permissions. Do not use automation against other players on services that prohibit it.
- Rooki's live move chooser remains intentionally weak and does not consult Stockfish. Stockfish only reviews completed games.

## Next v0.3 steps

1. Detect board orientation and recognize pieces/squares.
2. Synchronize the recognized position with python-chess and confirm whose turn it is.
3. Add a guarded mouse controller with explicit pause/stop and move verification.
4. Add local Windows TTS for Rooki's dialogue.
5. Add a central safety controller and manual override before enabling any interaction.

## Troubleshooting

- `No module named cv2`: activate `.venv` and run `pip install -e .`.
- `No module named mss`: activate `.venv` and run `pip install -e .`.
- OpenCV selection window does not appear: make sure you're running a normal desktop session, not a headless terminal/remote environment without GUI support.
- Stockfish not found: check `$env:STOCKFISH_PATH` points to the actual executable.
- Never commit Twitch tokens, API keys, private screenshots, or local database files.
