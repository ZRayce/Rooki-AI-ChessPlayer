<p align="center">
  <img src="docs/assets/rooki_hero_banner.png" alt="Rooki.exe v2.4 — AI Chess Companion & Living 2.5D VTuber Studio starring Rooki as Official Repo Ambassador" width="100%">
</p>

<h1 align="center">♟️ ROOKI.exe v2.4</h1>

<p align="center">
  <strong>Local-first AI Chess Companion, Board-Reading Commentator &amp; Living 2.5D VTuber Studio for Windows.</strong><br>
  <em>“Every move is a lesson. Every loss is a level up.”</em>
</p>

<p align="center">
  <img alt="Version" src="https://img.shields.io/badge/version-2.4.0-7c3aed?style=for-the-badge">
  <img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-3b82f6?style=for-the-badge">
  <img alt="Platform" src="https://img.shields.io/badge/platform-Windows-1d4ed8?style=for-the-badge">
  <img alt="Sprites" src="https://img.shields.io/badge/VTuber%20Sprites-16%20RGBA-e879f9?style=for-the-badge">
  <img alt="Tests" src="https://img.shields.io/badge/tests-246%20passing-15803d?style=for-the-badge">
  <img alt="Offline First" src="https://img.shields.io/badge/offline--first-no%20keys%20required*-fbbf24?style=for-the-badge">
</p>

---

> **Hi! I’m Rooki** — your lavender twin-tailed chess companion, commentator, and official repo ambassador. 👑  
> Play casual solo chess with zero calibration, train tactical puzzles for XP, watch me react live with **16 studio-painted expressions & real audio-reactive lip-sync**, or plug me straight into **OBS, Twitch, YouTube Live, and Kick** in minutes — even on a **Potato PC**.

<p align="center">
  <img src="docs/assets/rooki_features_card.png" alt="Rooki.exe feature highlights — Verified Vision, Stockfish + Strategy, Expressive Human Voice, Multi-Platform Chat, Potato-PC Ready, Safety & Privacy" width="100%">
</p>

---

## ⚡ Quick Start (Windows — 1 Step)

### Option A — Double-Click Launcher *(Fastest)*
1. Double-click **`Launch_Rooki.bat`** in the project folder.
   - Creates `.venv`, installs dependencies (`voice`, `twitch`, `dev`), creates `.env`, auto-discovers Stockfish & Vosk if present, runs preflight + offline smoke tests, and opens the **Rooki Control Center** in the signature **Royal Plum** theme!

### Option B — PowerShell Setup
```powershell
.\setup_rooki.ps1
.\scripts\launch_rooki.ps1
```

### Option C — Manual Virtual Environment
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[voice,twitch,dev]"
rooki-setup
rooki
```

> **Tip for low-spec laptops:** Open **Play & Vision → Quick Setup & PC Performance** and click **🥔 Potato PC** (or **⚡ 1-Click Auto-Setup**) to auto-tune engine threads (`1T / 16MB`), vision FPS (`6 FPS`), blur-free OBS (`24 FPS`), board supersampling (`1×`), and auto-fitting 720p/768p windows.

---

## 🎀 Meet Rooki — 16 Studio-Painted Sprites & Living 2.5D Rig

<p align="center">
  <img src="docs/assets/rooki_expressions_showcase.png" alt="All 16 studio-painted Rooki 2D VTuber sprites with 3-state lip-sync and Evil Rooki trio" width="100%">
</p>

- **16 pixel-locked 512×512 transparent RGBA sprites** (`0.00px` alignment drift, `0` white-fringe pixels) built around one cohesive design:
  - Core & Talking: `idle`, `mouth_half`, `happy`, `blink`, `wink`
  - Smug Queen Trio: `smug`, `smug_half`, `smug_talk` *(peeking anime fang!)*
  - Big Emotions: `excited` *(starry irises)*, `blush`, `cry` *(glossy tears)*, `angry`, `surprised`
  - Evil Rooki Trio: `evil`, `evil_half`, `evil_talk` *(ruby-crimson eyes & double-fang grin!)*
- **Audio-Reactive 3-State RMS Lip-Sync** (`lipsync.py`, `voice.py`): mouth animation (`closed`, `half_open`, `wide_open`) follows the real playback waveform with EMA smoothing, noise floor, hysteresis, and instant reset on interruption.
- **Smooth Damped Harmonic Spring Rig** (`stream_overlay.py`, `theme.py`): unified JS physics on OBS (zero conflicting CSS animations!), radial halo glow, HiDPI particles, audio-reactive equalizer bars, auto-blink + playful 10% wink loop, **click-to-headpat heart bursts**, plus the desktop Tk `AnimatedAvatarCanvas`.
- **Potato-PC & Accessibility Friendly:** honors `prefers-reduced-motion`, `?low_effects=1`, and `?potato=1` (strips halo & image filters, caps particles at 12).

---

## 😈 Two Personalities. One Rook Crown.

<p align="center">
  <img src="docs/assets/rooki_duality_promo.png" alt="Normal Rooki vs Evil Rooki — 1-click toggle with distinct voice, aura, and identical safety guardrails" width="100%">
</p>

Flip between **Normal Rooki** and **Evil Rooki** in one click from the **OBS & VTuber Studio**, right inside the **Practice Board** header, or from chat (`!rooki evil` / `!rooki normal`).
- Timed **2-minute Evil Mode** automatically reverts to Normal when the timer ends.
- Voice rate/pitch deltas, crimson-violet aura, dedicated ruby-eyed sprites, and theatrical roasts change together — while **chess legality, `ActionGuard`, and Emergency Stop stay 100% locked and identical** in both modes.

---

## 🎬 Go Live in 60 Seconds — 4 Built-In OBS Overlays

<p align="center">
  <img src="docs/assets/rooki_obs_stream_kit.png" alt="Full 1080p OBS scene mockup showing all 4 Rooki browser sources working together" width="100%">
</p>

Copy any URL in one click from the **OBS & VTuber Studio** tab (loopback `127.0.0.1:8765` only — zero cloud accounts needed):

| OBS Browser Source | URL | Recommended Size | Themes / Flags |
|---|---|---|---|
| **Full Stream HUD** | `http://127.0.0.1:8765/overlay` | `780 × 260` | `?theme=neon` *(default Rooki Plum)*, `cozy`, `minimal`, `?potato=1` |
| **Transparent 2.5D VTuber** | `http://127.0.0.1:8765/avatar` | `512 × 512` | `?low_effects=1`, `?potato=1` *(click avatar to headpat!)* |
| **Live Chessboard + Eval Bar** | `http://127.0.0.1:8765/board` | `560 × 560` | `?theme=rooki_plum` *(default)*, `classic`, `ocean`, `midnight` |
| **Subtitles / Captions Bar** | `http://127.0.0.1:8765/captions` | `900 × 110` | `?theme=neon`, `cozy`, `minimal` |
| **Live JSON Snapshot** | `http://127.0.0.1:8765/state` | — | `lip_rms`, `lip_mouth`, `active_effects`, `profile`, `eval_white_pct`, `fen` |

Also includes a built-in **Studio Soundboard**, reusable non-overlapping live shoutout speech with **🔇 Stop**, **Auto VOD Highlight / Clip Logger** (`highlights.py`), **Zero-Dead-Air Stream Director** (`stream_director.py`), and optional OBS WebSocket v5 automation (`obs_integration.py`).

---

## ♟️ Two Ways to Play Immediately

### 1. Built-in Interactive Practice Board *(Zero Calibration)*
Click **Play Solo vs Rooki** (or **🧩 Tactical Puzzles** / **📡 Go Live Stream**) in the Control Center — or run `rooki-play`:
- **6 board themes:** `rooki_plum` *(flagship default!)*, `classic`, `wood`, `ocean`, `midnight`, `lichess_wood`.
- Drag-and-click play, legal-move dots, promotion picker (`Q`/`R`/`B`/`N`), chess clocks, replay scrubber, `FEN`/`PGN` import & copy, **Ask Rooki** offline bar, **Hint** arrow, **Chat Vote** polls, live verified eval bar, opening recognition, **XP/Level/Achievements Training Arc**, and post-game coaching review.

### 2. Live Screen Vision Companion *(Permitted Local / Analysis Boards)*
1. Open your permitted local practice board (or click **🎯 Vision Target** in the Control Center).
2. In **Play & Vision**, pick the target window, operating mode (`observe`, `analysis`, `assisted_play`, `practice_automation`, `stream`), and playing style, then click **Launch Vision Companion**.
   - **Real-time move tracking:** `BoardMotionDetector` verifies board stability fast, with **64/64 orientation checks** and live Stockfish eval swings.
   - **Easy calibration:** tick **Bootstrap Move-1 Board**, use **📸 Auto-Calibrate Move-1 Pic**, or open **🎨 Manual Calibrator** (`S` saves a frame, `Z` undoes).
3. Monitor everything from the **Rooki-themed Floating Live HUD** (`Start Game`, `Approve Move`, `Pause`, `Resume`, `Rescan`, `Flip`, `Preview`, `Mute`, `Diag`, click-to-headpat avatar, and red **`E-STOP`**). Global kill-switch: **`Ctrl+Shift+Esc`**.

---

## 💬 Multi-Platform Live Chat & Privacy-First Memory

Open the **Stream Chat** tab inside the Control Center:

| Platform | Easiest Setup *(Read + Voice Replies)* | Optional Full Bot *(Also Post Written Replies)* |
|---|---|---|
| **Twitch** | **Zero tokens required!** Enter your channel name and click **Connect Live Chat** (anonymous WebSocket IRC). | Paste `Client ID` + `Access Token` (`user:read:chat`, `user:write:chat`) — stored privately in `.env`. |
| **YouTube Live** | Paste your live watch URL (or 11-char Video ID) + `YouTube Data API v3 Key`. | Optional `YouTube OAuth Token` (`youtube.force-ssl`) in `.env`. |
| **Kick** | **Zero API keys required!** Enter your Kick channel slug (optional Chatroom ID). | Optional `Kick Access Token` in `.env`. |

- **Smart filtering & commands:** skips spam/duplicates and blocks prompt-injection attempts; answers `@rooki` mentions, board/eval/opening questions, move legality checks, and streamer commands (`!rooki clip`, `stats`, `hint`, `hype`, `roast`, `evil`, `normal`).
- **Per-viewer SQLite memory** (`data/rooki_memory.sqlite3`): platform-scoped profiles (`platform:id`) with immediate viewer opt-out/deletion (`!rookimemory off`, `!rookimemory on`, `!rookiforget`), retention pruning, sensitive-data filtering, and a creator **Viewer Profiles** inspector in **Health & Memory**.
- **Optional Fact-Grounded LLM** (`llm_commentary.py`): supports local [Ollama](https://ollama.com/) (`http://127.0.0.1:11434/v1`) or any OpenAI-compatible HTTP endpoint — strictly validated JSON output, grounded on verified chess facts, zero action execution, short timeout, and **100% deterministic offline fallback**.
- **Built-in Offline Chat Simulator:** test viewer comments, mod commands, and voice answers before going live.

---

## 🎙️ Expressive Human Voice & Offline Stockfish

- **Tier 1 — Expressive Neural Voice *(Recommended)*:** free Microsoft Neural voice via `edge-tts` — defaults to natural young-adult **`en-US-AvaMultilingualNeural`** at `0.0st` pitch shift with clause-aware emotion prosody (`voice_prosody.py`: excitement, smug confidence, gentle empathy, fired-up energy, shy warmth, dramatic shock).
- **Tier 2 — 100% Offline Fallback:** warm local Windows SAPI fallback that works with zero internet.
- **Offline Mic Commands *(Optional)*:** drop `vosk-model-small-en-us-0.15` into `data/` and say **“Hey Rooki”** (or press **F2**) for echo-guarded commands (`pause`, `resume`, `rescan`, `status`, `explain move`, `evaluation`, `last move`, `approve move`, `reject move`, `mute`, `unmute`, `I am white/black`, **`emergency stop`**).
- **Stockfish *(Optional)*:** drop Stockfish into `./stockfish/` or browse to the `.exe` in **Setup & Voice**. Without Stockfish, Rooki uses her built-in alpha-beta `StrategicBrain`.

---

## 🛠️ CLI Entry Points

| Command | Purpose |
|---|---|
| `rooki` / `python -m rooki` | Launch the Royal-Plum Desktop Control Center |
| `rooki-play` / `python -m rooki --play` | Launch the built-in Practice Board vs Rooki |
| `python -m rooki --puzzles` | Launch Tactical Chess Puzzle Trainer mode |
| `python -m rooki --vision-target` | Launch Practice Board in clean Vision Target mode |
| `rooki-vision` / `python -m rooki.vision` | Launch live Screen Vision Companion directly |
| `rooki-setup` / `python -m rooki.setup_wizard` | Guided first-time setup & auto-discovery |
| `rooki-check` / `python -m rooki.diagnostics` | Privacy-safe system preflight (20 checks) |
| `python -m rooki.stream_smoke` | Offline chess → personality → OBS → checkpoint smoke test |
| `python -m rooki.calibrate --image <file>` | Interactive auto-detecting piece theme calibrator |
| `python -m rooki.notebook --help` | Inspect, search, export, or delete local memory |

---

## 🛡️ Fair-Play, Safety & Privacy Boundaries

- **Permitted environments only:** screen automation is strictly for local practice boards, analysis boards, and environments that explicitly allow automation — **never** automate rated games against unsuspecting humans or bypass platform fair-play controls.
- **Verification before action:** every move passes `ActionGuard` and `EmergencyStopController` checks, and reported moves require independent post-move verification. LLMs can **never** pick illegal moves, run commands, or alter settings.
- **Local-first & private:** `.env`, `data/`, and `logs/` stay untracked in Git. Secrets are never stored in `settings.json` or logged, and local memory can be exported or wiped at any time.

---

## 📚 Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Character Bible](docs/CHARACTER_BIBLE.md)
- [Configuration](docs/CONFIGURATION.md)
- [Security & Privacy](docs/SECURITY.md)
- [Testing & Quality](docs/TESTING.md)
- [Changelog](CHANGELOG.md)

<p align="center">
  <sub>\*Core chess play, 16-sprite VTuber, OBS overlays, offline voice fallback, and Twitch/Kick read-only chat require zero API keys.</sub>
</p>
