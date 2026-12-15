# Rooki.exe v2.4 — Local-First AI Chess Companion & VTuber Studio

> **Every move is a lesson. Every loss is a level up.**

Rooki is a modular Windows-first AI chess streamer built around eight pillars:
**Eyes** (verified board & piece perception), **Brain** (Stockfish + local strategy + opening/tactic understanding),
**Hands** (guarded move execution state machine + built-in local practice board), **Voice** (echo-guarded offline Vosk commands + interruptible local TTS),
**Personality** (character bible + 10-state emotion model + commentary scheduler), **Memory** (transparent local SQLite archive & recurring mistake analysis),
**Stage** (animated SVG avatar, multi-view OBS overlays, optional OBS WebSocket, moderated Twitch chat), and **Control & Safety** (independent emergency stop, action guards, desktop Control Center).

---

## Easiest Setup (Windows — 1 Step)

### Option A: Double-click launcher (fastest)
1. Double-click **`Launch_Rooki.bat`** in the project folder.
   - On first run, it automatically creates `.venv`, installs dependencies (`voice`, `twitch`, `dev`), creates `.env`, auto-detects Stockfish & Vosk if present, runs preflight + offline smoke tests, and opens the **Rooki Control Center**!

### Option B: PowerShell setup
```powershell
.\setup_rooki.ps1
.\scripts\launch_rooki.ps1
```

### Option C: Manual virtual environment
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[voice,twitch,dev]"
rooki-setup
rooki
```

---

## Two Ways to Play Immediately

### 1. Instant Play on the Built-in Practice Board (zero calibration)
Click **Play Built-in Board vs Rooki** inside the Control Center — or run:
```powershell
rooki-play
```
Includes 4 board themes (`classic`, `wood`, `ocean`, `midnight`), drag-and-click play, legal-move dots, promotion picker (`Q`/`R`/`B`/`N`), verified eval bar, opening name recognition, plain-English move explanations, spoken commentary, OBS overlay updates, and post-game coaching review.

### 2. Live Screen Vision Companion (permitted local / practice / analysis boards)
1. Open your permitted local practice board (or click **Open Permitted Vision Target Board** in the Control Center).
2. In the **Rooki Control Center**, pick the target window, operating mode (`Observe`, `Analysis`, `Assisted Play`, `Practice Automation`, or `Stream`), playing style, and click **Launch Vision Companion**.
   - Fresh Move-1 game? Tick **Bootstrap from Move-1 Board** — Rooki verifies all 64 squares AND checks White/Black orientation polarity before saving a theme profile.
   - Custom theme / mid-game? Press **S** in preview to save a screenshot, then click **Calibrate From Screenshot** (the calibrator auto-detects the 8x8 board, shows live coverage, supports `Z` undo, and runs leave-one-out self-evaluation on save).
3. Watch the floating HUD (`Start Game`, `Approve Move`, `Pause`, `Resume`, `Rescan`, `Flip`, `Preview`, `Mute`, `Diag`, and red **`E-STOP`**). Global emergency stop hotkey: **`Ctrl+Shift+Esc`**.

---

## CLI Entry Points

| Command | Purpose |
|---|---|
| `rooki` / `python -m rooki` | Launch the Desktop Control Center GUI |
| `rooki-play` / `python -m rooki --play` | Launch the built-in interactive Practice Board vs Rooki |
| `python -m rooki --vision-target` | Launch built-in Practice Board in clean Vision Target mode |
| `rooki-vision` / `python -m rooki.vision` | Launch live screen vision companion directly |
| `rooki-setup` / `python -m rooki.setup_wizard` | Run guided first-time setup & auto-discovery |
| `rooki-check` / `python -m rooki.diagnostics` | Run privacy-safe preflight checks |
| `python -m rooki.stream_smoke` | Run offline chess -> personality -> OBS overlay -> checkpoint smoke test |
| `python -m rooki.calibrate --image <file>` | Interactive auto-detecting piece theme calibrator |
| `python -m rooki.notebook --help` | Inspect, search, export, or delete local memory & learning patterns |

---

## OBS Streaming Overlays & Living 2.5D Anime Rook VTuber (100% Local)

Rooki ships with 10 custom transparent 2D Anime Rook-inspired VTuber sprites (9 expressions: `idle`, `happy`, `smug`, `surprised`, `blink`, `excited`, `blush`, `cry`, `angry` + `rooki_mouth_half.png` for 3-state audio-reactive RMS lip-sync).

**Phase 1 & 2 Highlights (v2.4 — Feature Branch):**
- **Audio-Reactive RMS Lip-Sync (`lipsync.py`, `voice.py`):** Mouth animation (`closed`, `half_open`, `wide_open`) follows actual playback audio with EMA smoothing, noise floor, hysteresis, and immediate reset on stop or interruption.
- **2.5D Spring Motion & Bounded Canvas Effects (`avatar_director.py`, `stream_overlay.py`):** Frame-rate-independent damped spring bounce/sway, verified-event particle bursts (`golden_sparkles`, `chess_pieces`, `checkmate_burst`, `hearts`, `star_burst`, `rain_shake`, `evil_aura`), automatic hidden-tab pause, `prefers-reduced-motion`, and `?low_effects=1` mode.
- **Normal & Evil Rooki Profiles (`personality_profiles.py`):** 1-click toggle and timed Evil mode (with auto-return to Normal, vocal rate/pitch deltas, crimson-violet aura, and identical safety guardrails).
- **Fact-Grounded Optional LLM Commentary (`llm_commentary.py`):** Provider-neutral adapter (local Ollama + OpenAI-compatible HTTP) with strict JSON contract validation, verified-move grounding, action-pattern rejection, short timeouts, stale-state discard, and 100% offline deterministic fallback.
- **Platform-Scoped Viewer Memory (`memory.py`, `chat_responder.py`):** Minimal local SQLite profiles (`data/rooki_memory.sqlite3`) keyed by `platform:id` with `!rookimemory off`, `!rookimemory on`, `!rookiforget`, sensitive-data filtering, retention pruning, and a Creator Viewer Inspector/Delete dialog in **Health & Memory**.
- **Zero-Dead-Air Stream Director (`stream_director.py`, `commentary_scheduler.py`):** Deterministic silence-aware planner with creator-speech preemption, cooldowns, 10-minute ambient rate caps, Quiet Mode toggle, and Emergency Stop override.

When OBS overlay is enabled (default port `8765`, loopback `127.0.0.1` only):
- **`http://127.0.0.1:8765/overlay`** — Full streamer HUD (2.5D Anime Rook VTuber, captions, verified eval bar, opening name, moves, mic badge)
- **`http://127.0.0.1:8765/avatar`** — Transparent full-size animated 2.5D Anime Rook VTuber (supports `?low_effects=1`)
- **`http://127.0.0.1:8765/board`** — Live borderless chessboard + eval bar
- **`http://127.0.0.1:8765/captions`** — Clean subtitle bar only
- **`http://127.0.0.1:8765/state`** — Live JSON state snapshot (includes `lip_rms`, `lip_mouth`, `active_effects`, `profile`, `aura`)

Optional OBS WebSocket v5 automation is available via `rooki.obs_integration` (requires `OBS_WS_PASSWORD` in `.env` if enabled; Rooki runs completely fine without OBS).

---

## Easy Multi-Platform Live Comment Section & AI Replies (Twitch • YouTube Live • Kick)

Open the **Stream Chat & Platforms** tab inside the Rooki Control Center (`Launch_Rooki.bat` / `rooki`):

| Platform | Easiest Setup (Read & Speak Replies Aloud) | Full Setup (Also Post Written Replies in Chat) |
|---|---|---|
| **Twitch** | **Zero tokens required!** Enter ONLY your Twitch channel name and click **Connect Live Chat** (uses official anonymous Twitch WebSocket IRC). | Optional: paste `Client ID` + `Access Token` (`user:read:chat`, `user:write:chat`) — saved privately in `.env`. |
| **YouTube Live** | Paste your YouTube Live watch URL (or 11-char Video ID) + `YouTube Data API v3 Key`. | Optional: add `YouTube OAuth Token` (`youtube.force-ssl`) in `.env`. |
| **Kick** | **Zero API keys required!** Enter ONLY your Kick channel slug (and optional Chatroom ID). | Optional: add `Kick Access Token` in `.env`. |

### Smart "Read and Answer If Needed" AI Responder
- **Automatically filters noise:** Skips emote/hype spam (`lol`, `pog`, `gg`), duplicates, and prompt-injection attempts while enforcing per-user & global rate limits.
- **Answers when relevant:** Responds to direct mentions (`@rooki` / `Hey Rooki`), viewer questions (turn, opening, verified eval, last move, move explanation), `!rooki` commands, and checks whether viewer move suggestions (`"play Nf3!"`) are actually legal on the live verified board!
- **Optional free-form LLM brain:** Tick **Enable optional Ollama / LLM chat brain** (works out-of-the-box with local [Ollama](https://ollama.com/) at `http://127.0.0.1:11434/v1` or any OpenAI-compatible API).
- **Built-in Chat Simulator:** Test viewer comments, mod commands, and Rooki's spoken + written answers right inside the Control Center before going live.

---

## Optional Stockfish & Offline Voice Setup

- **Stockfish (optional):** Download Stockfish from [stockfishchess.org](https://stockfishchess.org/download/), extract into `./stockfish/` or select the `.exe` in the **Setup & Devices** tab (or set `STOCKFISH_PATH` in `.env`). Without Stockfish, Rooki seamlessly falls back to her local alpha-beta `StrategicBrain`.
- **Offline Voice Commands (optional):** Extract `vosk-model-small-en-us-0.15` into `data/vosk-model-small-en-us-0.15` (or browse in **Setup & Devices**). Say **"Hey Rooki"** or press **F2** for commands: `pause`, `resume`, `rescan`, `status`, `explain move`, `evaluation`, `last move`, `approve move`, `reject move`, `mute`, `unmute`, `I am white/black`, or **`emergency stop`** (honored immediately). TTS echo guarding prevents Rooki from reacting to her own voice.
- **Cute Anime Girl Voice (2-tier TTS):**
  - **Tier 1 (Neural Girl Voices — Recommended):** Free Microsoft Neural voices via `edge-tts` (`en-US-AnaNeural`, `en-GB-MaisieNeural`, `en-US-AriaNeural`, `en-US-JennyNeural`, `en-US-MichelleNeural`) with mood-responsive pitch & speed. Click **⬇ Neural Voice** in **Setup & Devices** (or run `.\setup_rooki.ps1`) to install.
  - **Tier 2 (100% Offline Cute Fallback):** Automatically pitch-lifts installed local Windows SAPI voices (`+2.8` semitones configurable slider in **Setup & Devices**) so Rooki sounds youthful and cute even completely offline.

---

## Fair-Play, Safety & Privacy Boundaries

- **Permitted environments only:** Screen automation is strictly intended for local practice boards, analysis boards, and environments that explicitly permit automation. **Never** automate rated games against unsuspecting human opponents or bypass platform fair-play/anti-cheat controls.
- **Verification before action:** Every move passes `ActionGuard` and `EmergencyStopController` checks, and reported successful moves require independent post-move visual/board verification.
- **Local-first & private:** `.env`, `data/`, and `logs/` are ignored by Git. Credentials are never logged, never stored in `settings.json`, and redacted from event/diagnostic exports. Memory can be exported or cleared at any time.

---

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Character Bible](docs/CHARACTER_BIBLE.md)
- [Configuration](docs/CONFIGURATION.md)
- [Security & Privacy](docs/SECURITY.md)
- [Testing & Quality](docs/TESTING.md)
- [Changelog](CHANGELOG.md)
