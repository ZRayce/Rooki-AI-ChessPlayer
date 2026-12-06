# Rooki.exe — v1.0 personality, memory and perception upgrade

> Every move is a lesson. Every loss is a level up.

Rooki is a beginner-style chess streamer project with a deliberately imperfect live move policy,
a post-game Stockfish coach, desktop board vision, offline voice, Twitch chat controls,
persistent memory, and a local OBS overlay.

## Quick setup

1. Install the project in a Windows PowerShell virtual environment:

   ```powershell
   py -3.12 -m venv .venv
   .\\.venv\\Scripts\\Activate.ps1
   python -m pip install --upgrade pip
   pip install -e ".[voice,twitch]"
   ```

2. Copy `.env.example` to `.env` and fill in only the integrations you want to use.
   See [the configuration guide](docs/CONFIGURATION.md). Keep `.env` private.
3. Run the preflight check with `python -m rooki.diagnostics`.
4. Start a local practice game with `python -m rooki`.
5. Start the official Lichess Bot adapter:

   ```powershell
   python -m rooki.lichess_bot --overlay --twitch
   ```

   On first launch, Rooki asks for the separate Lichess account(s) allowed to challenge her.
   She saves them in `data/lichess_allowlist.json`; future launches need no username argument.
   Add another trusted account later with `--allow-user USERNAME`.

The Vosk model is picked up from `ROOKI_VOSK_MODEL` when configured. Omit `--twitch`
if Twitch chat is not configured.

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

## Lichess play boundaries

Lichess Bot accounts play challenge games only. A separate personal Lichess account must send
the challenge to Rooki; an account cannot challenge itself. The adapter only accepts explicitly
casual standard challenges from usernames on the locally saved allow-list. Never use desktop automation to
assist in human-rated games or bypass platform restrictions.

## What v1.0 improves

- Adds a searchable local notebook for preferences, facts and memorable moments, with additive SQLite migration so existing game archives survive.
- Rooki now has playful creator-style reactions, chat prompts, a training-arc voice and a memory recap.
- Lichess sessions connect the personality to the same local notebook; a notebook failure never interrupts a game.
- Board vision now requires two consecutive matching recognized positions before it enables legal targets or move execution.
- Piece recognition combines shape and HSV color cues to better distinguish light and dark pieces in a calibrated theme.
- Mouse control rejects coordinates outside the captured window before moving the desktop pointer.
- Keeps the OBS overlay local-only and the Lichess adapter on official Bot API endpoints.

### Local notebook

Rooki stores her notebook in `data/rooki_memory.sqlite3` on your PC. It is not uploaded to the repository. Memory supports categories, importance, confidence, search, a recent-moments journal, and explicit forgetting by memory ID. Use `python -m rooki.notebook stats`, `python -m rooki.notebook list`, `python -m rooki.notebook remember "Likes playful commentary" --category preference`, or `python -m rooki.notebook --help`.

## Supported play surfaces

- **Lichess:** official Bot API for approved casual standard challenges only. This is the preferred autonomous online route.
- **Browser vision:** captures a selected browser window and reads a calibrated board theme; intended for local practice and analysis boards where automation is permitted. Board detection remains theme-dependent and refuses uncertain positions.
- **Chess.com:** the vision layer may inspect a visible practice/analysis board, but there is no official Chess.com bot integration in this build. Do not automate rated games against human opponents or bypass site protections.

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
