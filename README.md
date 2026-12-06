# Rooki.exe — v0.2 Chess Brain

Rooki is a beginner-style chess streamer prototype for Windows 11. The goal is to let her play imperfectly, save her games, then use Stockfish as a *post-game coach* to identify mistakes. Stockfish is not used to choose her live moves.

## What v0.2 adds
- Beginner-style legal move selection (`brain.py`).
- SQLite game archive and persistent lessons (`memory.py`).
- Post-game review with Stockfish (`review.py`).
- UCI engine support and configurable path (`config.py`).
- Human-vs-Rooki console game (`game.py`).

## Windows 11 setup

Install Python 3.12+ from https://www.python.org/downloads/windows/ and check **Add python.exe to PATH** in the installer.

Open PowerShell in this folder:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If PowerShell blocks activation for this terminal only:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Download the current Windows Stockfish build from https://stockfishchess.org/download/ and extract it. Set the full path to the executable in PowerShell before launching:

```powershell
$env:STOCKFISH_PATH = "C:\Tools\Stockfish\stockfish-windows-x86-64-avx2.exe"
python -m rooki
```

Use the exact `.exe` filename you downloaded. If that build does not run on your CPU, choose a more compatible Windows build from the official download page (avoid assuming AVX2 support).

## Play
You play White; Rooki plays Black. Enter SAN moves such as `e4`, `Nf3`, `Bc4`, or `O-O`. Type `quit` to end early. At the end, Rooki reviews the saved game if Stockfish is configured.

## Important design boundary
Rooki's live move chooser is intentionally weak and does not consult Stockfish. Stockfish only reviews completed games. The initial review creates human-readable candidate lessons; it does not magically retrain a model. v0.3 will turn those lessons into measurable practice and adaptive heuristics.

## Troubleshooting
- `py is not recognized`: reinstall Python and enable the Python Launcher / PATH.
- `No module named chess`: activate `.venv` and run `pip install -r requirements.txt`.
- Stockfish not found: check `$env:STOCKFISH_PATH` points to the actual executable.
- Engine won't start: select a compatible official Windows build and verify it launches directly.

## Stream safety (later)
Before Twitch integration, add command cooldowns, chat length limits, moderator controls, a pause/stop command, and human override. Never commit Twitch tokens or API keys.
