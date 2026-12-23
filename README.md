<p align="center">
  <img src="docs/assets/rooki_hero_banner.png" alt="Rooki.exe v2.4 — Talent No. R-001, Official Ambassador & Host" width="100%">
</p>

<h1 align="center">ROOKI.exe</h1>

<p align="center">
  <strong>Local-first AI Chess Companion, Board-Reading Commentator &amp; Living 2.5D VTuber Studio</strong><br>
  <em>“Every move is a lesson. Every loss is a level up.”</em>
</p>

<p align="center">
  <img alt="Version" src="https://img.shields.io/badge/VERSION-2.4.0-141021?style=flat-square&labelColor=6344a6">
  <img alt="Python" src="https://img.shields.io/badge/PYTHON-3.10%2B-141021?style=flat-square&labelColor=514275">
  <img alt="Platform" src="https://img.shields.io/badge/PLATFORM-WINDOWS-141021?style=flat-square&labelColor=514275">
  <img alt="Sprites" src="https://img.shields.io/badge/VTUBER_MODEL-16_RGBA_SPRITES-141021?style=flat-square&labelColor=c59f50">
  <img alt="Tests" src="https://img.shields.io/badge/TESTS-246_PASSING-141021?style=flat-square&labelColor=2e6f56">
  <img alt="Offline First" src="https://img.shields.io/badge/MODE-LOCAL--FIRST-141021?style=flat-square&labelColor=7d162a">
  <img alt="License" src="https://img.shields.io/badge/LICENSE-ALL_RIGHTS_RESERVED-141021?style=flat-square&labelColor=473a5e">
</p>

<p align="center">
  <a href="#quick-start">Quick Start</a> &nbsp;/&nbsp;
  <a href="#meet-rooki">Meet Rooki</a> &nbsp;/&nbsp;
  <a href="#expression-sheet--living-rig">Expressions</a> &nbsp;/&nbsp;
  <a href="#dual-persona">Evil Rooki</a> &nbsp;/&nbsp;
  <a href="#obs-broadcast-stage">OBS Overlays</a> &nbsp;/&nbsp;
  <a href="#live-chat--memory">Live Chat</a> &nbsp;/&nbsp;
  <a href="#safety--privacy">Safety</a>
</p>

---

## Meet Rooki

<table>
  <tr>
    <td width="34%" align="center" valign="middle">
      <img src="src/rooki/assets/avatar/rooki_wink.png" alt="Rooki winking in her Royal Chess Academy blazer" width="260"><br>
      <sub><b>TALENT NO. R-001</b> &middot; V3 ROYAL CHESS ACADEMY</sub>
    </td>
    <td width="66%" valign="top">
      <p><strong>Rooki</strong> is the official face and voice of <strong>Rooki.exe</strong> — a lavender twin-tailed chess companion wearing an obsidian-plum academy blazer, gold-piped dark-checkered lapels, rook hairpins, and an amethyst-inlaid rook crown.</p>
      <table>
        <tr><td><b>Role</b></td><td>AI Chess Companion, Commentator &amp; Stream Host</td></tr>
        <tr><td><b>Alter-Ego</b></td><td>Evil Rooki (ruby eyes, wine hair, double-fang grin)</td></tr>
        <tr><td><b>Voice</b></td><td><code>en-US-AvaMultilingualNeural</code> (0.0st) + offline SAPI fallback</td></tr>
        <tr><td><b>Brain</b></td><td>Stockfish 19 + local alpha-beta <code>StrategicBrain</code></td></tr>
        <tr><td><b>Stage</b></td><td>4 loopback OBS overlays + live desktop Tk <code>AnimatedAvatarCanvas</code></td></tr>
        <tr><td><b>Catchphrase</b></td><td><em>“Every move is a lesson. Every loss is a level up.”</em></td></tr>
      </table>
      <p><sub>Zero cloud accounts or API keys are required for core chess play, the 16-sprite VTuber rig, OBS overlays, offline TTS fallback, or Twitch/Kick read-only chat.</sub></p>
    </td>
  </tr>
</table>

<p align="center">
  <img src="docs/assets/rooki_features_card.png" alt="Rooki.exe System Profile — 6 core pillars" width="100%">
</p>

---

## Ambassador Gallery

<table>
  <tr>
    <td align="center" width="20%">
      <img src="src/rooki/assets/avatar/rooki_happy.png" alt="Rooki Happy" width="160"><br>
      <sub><b>01 / HAPPY</b><br>Default stream smile</sub>
    </td>
    <td align="center" width="20%">
      <img src="src/rooki/assets/avatar/rooki_excited.png" alt="Rooki Excited" width="160"><br>
      <sub><b>02 / EXCITED</b><br>Starry-eyed tactics hype</sub>
    </td>
    <td align="center" width="20%">
      <img src="src/rooki/assets/avatar/rooki_smug_talk.png" alt="Rooki Smug Talk" width="160"><br>
      <sub><b>03 / SMUG FANG</b><br>Calculated traps</sub>
    </td>
    <td align="center" width="20%">
      <img src="src/rooki/assets/avatar/rooki_blush.png" alt="Rooki Blush" width="160"><br>
      <sub><b>04 / BLUSH</b><br>Click-to-headpat</sub>
    </td>
    <td align="center" width="20%">
      <img src="src/rooki/assets/avatar/rooki_evil_talk.png" alt="Evil Rooki" width="160"><br>
      <sub><b>05 / EVIL FANG</b><br>Timed boss mode</sub>
    </td>
  </tr>
</table>

---

## Quick Start (Step-by-Step Setup &amp; Recovery)

### 1. Prerequisites
- **Windows 10/11** with **Python 3.10+** installed from [python.org](https://www.python.org/downloads/windows/) *(include **tcl/tk**, enabled by default, and check **Add Python to PATH**)*.
- Confirm Python is available:
  ```powershell
  py -3 --version
  ```

### 2. Clone the Repository
```powershell
git clone https://github.com/ZRayce/Rooki-AI-ChessPlayer.git
cd Rooki-AI-ChessPlayer
```

### 3. First-Time Install &amp; Launch

#### Option A — Double-Click Launcher *(Fastest on Windows)*
Double-click **`Launch_Rooki.bat`**. On first launch it automatically invokes `setup_rooki.ps1` to create `.venv`, install `.[voice,twitch,dev]`, create `data/` + `logs/` + `.env`, auto-detect Stockfish &amp; Vosk if present, run preflight checks + offline smoke tests + unit tests, and open the **Royal Plum Control Center**.

#### Option B — PowerShell One-Shot
```powershell
.\setup_rooki.ps1
.\scripts\launch_rooki.ps1
```

#### Option C — Manual Virtual Environment *(Windows PowerShell)*
```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[voice,twitch,dev]"
rooki-setup --non-interactive
rooki
```

*(Note: `pip install .` also ships all 17 avatar PNGs and `MANIFEST.sha256` thanks to `package-data` in `pyproject.toml`, though editable `-e` is recommended for local development.)*

### 4. Optional Local Extras *(Rooki Runs Fine Without These)*
| Extra | Where to Put It | Needed For |
|---|---|---|
| **Stockfish `.exe`** | Extract into `./stockfish/` (or set `STOCKFISH_PATH` in `.env` / **Setup &amp; Voice**) | Full Stockfish 19 strength *(otherwise local `StrategicBrain` runs automatically)* |
| **Vosk English Model** | Extract `vosk-model-small-en-us-0.15` into `data/` | Offline `"Hey Rooki"` / `F2` mic commands |
| **`.env` Tokens** | Copy `.env.example` → `.env` (auto-created by setup) | Writing chat replies on Twitch/Kick, reading YouTube Live, OBS WebSocket password, optional LLM API keys |
| **Calibration JSON** | Save via **Play &amp; Vision → Auto-Calibrate Move-1 Pic** | Live Screen Vision on custom board themes *(Practice Board needs zero calibration)* |

### 5. Health Check &amp; Recovery Commands *(If Anything Ever Breaks)*
```powershell
# Re-sync dependencies if packages are missing or corrupted
.\.venv\Scripts\python.exe -m pip install --upgrade -e ".[voice,twitch,dev]"

# Verify environment, Stockfish, Vosk, avatar pack, and asset provenance (21 checks)
.\.venv\Scripts\python.exe -m rooki.diagnostics

# Verify SHA-256 manifest, PNG copyright chunks, and invisible LSB watermark (17 PNGs)
.\.venv\Scripts\python.exe -m rooki.integrity

# Offline end-to-end smoke test (chess -> personality -> OBS -> checkpoint)
.\.venv\Scripts\python.exe -m rooki.stream_smoke

# Full unit test suite
.\.venv\Scripts\python.exe -m unittest discover -s tests -q

# Re-run setup wizard without touching existing .env tokens
.\.venv\Scripts\python.exe -m rooki.setup_wizard --non-interactive
```

*(If you ever intentionally edit/replace Rooki's sprite PNGs as the owner, re-seal the manifest with `python -m rooki.integrity --seal`.)*

> **Running on a budget laptop / Potato PC?**  
> Open **Play &amp; Vision → Quick Setup &amp; PC Performance** and select **Potato PC** (or **1-Click Auto-Setup**). Rooki automatically scales Stockfish (`1 thread / 16 MB`), vision capture (`6 FPS`), blur-free OBS (`24 FPS`), board supersampling (`1×`), and auto-fitting 720p/768p windows.

---

## Expression Sheet &amp; Living Rig

<p align="center">
  <img src="docs/assets/rooki_expressions_showcase.png" alt="Expression Sheet R-001 — all 16 studio-aligned 512x512 RGBA sprites" width="100%">
</p>

- **16 pixel-locked 512×512 RGBA sprites** (`0.00px` drift, `0` white-fringe pixels) built on the **V3 Royal Chess Academy** master design:
  - **Core &amp; Lip-Sync:** `idle`, `mouth_half`, `happy`, `blink`, `wink`
  - **Smug Trio:** `smug`, `smug_half`, `smug_talk` *(peeking anime fang)*
  - **Reactions:** `excited` *(starry irises)*, `blush`, `cry` *(translucent tears)*, `angry`, `surprised`
  - **Evil Trio:** `evil`, `evil_half`, `evil_talk` *(burgundy-wine hair, ruby eyes, double-fang grin)*
- **Audio-Reactive 3-State Lip-Sync** (`lipsync.py`, `voice.py`): mouth states (`closed`, `half_open`, `wide_open`) follow the actual playback waveform with EMA smoothing, noise floor, hysteresis, and immediate reset on stop or interruption.
- **Unified Spring Animation** (`stream_overlay.py`, `theme.py`): damped harmonic spring rig on OBS (no conflicting CSS transform animations), radial halo glow, HiDPI particle canvas, live RMS equalizer bars, auto-blink + playful 10% wink loop, **click-to-headpat heart bursts**, and the desktop Tk `AnimatedAvatarCanvas`.
- **Lightweight Options:** supports `prefers-reduced-motion`, `?low_effects=1`, and `?potato=1` (disables halo/filters and caps particles at 12).

---

## Dual Persona

<p align="center">
  <img src="docs/assets/rooki_duality_promo.png" alt="Order vs Chaos — Normal Rooki and Evil Rooki alter-ego split poster" width="100%">
</p>

Switch between **Normal Rooki** and **Evil Rooki** in one click from the **OBS &amp; VTuber Studio** tab, the **Practice Board** header, or live chat (`!rooki evil` / `!rooki normal`).
- Timed **2-minute Evil Mode** automatically returns to Normal at expiry.
- Voice rate/pitch deltas, crimson aura, ruby-eyed sprites, and theatrical commentary update together — while **chess legality, `ActionGuard`, and Emergency Stop stay locked and identical** in both modes.

---

## OBS Broadcast Stage

<p align="center">
  <img src="docs/assets/rooki_obs_stream_kit.png" alt="OBS 1920x1080 Broadcast Stage Layout Guide showing all 4 transparent overlays" width="100%">
</p>

Copy any URL in one click from the **OBS &amp; VTuber Studio** tab (loopback `127.0.0.1:8765` only):

| Browser Source | URL | Recommended Size | Themes / Flags |
|---|---|---|---|
| **01 / Live Chessboard + Eval Bar** | `http://127.0.0.1:8765/board` | `560 × 560` | `?theme=rooki_plum` *(default)*, `classic`, `ocean`, `midnight` |
| **02 / Full Stream HUD** | `http://127.0.0.1:8765/overlay` | `780 × 260` | `?theme=neon` *(default Rooki Plum)*, `cozy`, `minimal`, `?potato=1` |
| **03 / Transparent 2.5D VTuber** | `http://127.0.0.1:8765/avatar` | `512 × 512` | `?low_effects=1`, `?potato=1` *(click avatar to headpat)* |
| **04 / Subtitles Bar** | `http://127.0.0.1:8765/captions` | `900 × 110` | `?theme=neon`, `cozy`, `minimal` |
| **JSON State Snapshot** | `http://127.0.0.1:8765/state` | — | `lip_rms`, `lip_mouth`, `active_effects`, `profile`, `eval_white_pct`, `fen` |

Also included: built-in **Studio Soundboard**, reusable non-overlapping Studio speech playback with **Stop**, **Auto VOD Highlight / Clip Logger** (`highlights.py`), **Zero-Dead-Air Stream Director** (`stream_director.py`), and optional OBS WebSocket v5 automation (`obs_integration.py`).

---

## Two Ways to Play

### 1. Built-In Interactive Practice Board *(Zero Calibration)*
Click **Play Solo vs Rooki** (or **Tactical Puzzles** / **Go Live Stream**) in the Control Center — or run `rooki-play`:
- **6 board themes:** `rooki_plum` *(default)*, `classic`, `wood`, `ocean`, `midnight`, `lichess_wood`.
- Click or drag-and-drop play, legal-move dots, promotion picker (`Q`/`R`/`B`/`N`), chess clocks, replay scrubber, `FEN`/`PGN` import &amp; copy, **Ask Rooki** offline bar, **Hint** arrow, **Chat Vote** polls, live verified eval bar, opening recognition, **XP/Achievements Training Arc**, and post-game coaching review.

### 2. Live Screen Vision Companion *(Permitted Local / Analysis Boards)*
1. Open your permitted local practice board (or click **Vision Target** in the Control Center).
2. In **Play &amp; Vision**, select the target window, operating mode (`observe`, `analysis`, `assisted_play`, `practice_automation`, `stream`), and playing style, then click **Launch Vision Companion**.
   - `BoardMotionDetector` tracks real-time moves with **64/64 orientation checks** and live Stockfish eval swings.
   - Calibration options: **Bootstrap Move-1 Board**, **Auto-Calibrate Move-1 Pic**, or **Manual Calibrator** (`S` saves a screenshot, `Z` undoes).
3. Monitor and control live play from the **Royal Plum Floating HUD** (`Start Game`, `Approve Move`, `Pause`, `Resume`, `Rescan`, `Flip`, `Preview`, `Mute`, `Diag`, click-to-headpat avatar, and `E-STOP`). Global kill-switch: **`Ctrl+Shift+Esc`**.

---

## Live Chat &amp; Memory

Open **Stream Chat** in the Control Center:

| Platform | Easiest Setup *(Read + Voice Replies)* | Optional Full Bot *(Written Chat Replies)* |
|---|---|---|
| **Twitch** | **Zero tokens required.** Enter your channel name and click **Connect Live Chat** (anonymous WebSocket IRC). | Optional `Client ID` + `Access Token` (`user:read:chat`, `user:write:chat`) saved privately in `.env`. |
| **YouTube Live** | Paste your YouTube Live watch URL (or 11-char Video ID) + `YouTube Data API v3 Key`. | Optional `YouTube OAuth Token` (`youtube.force-ssl`) in `.env`. |
| **Kick** | **Zero API keys required.** Enter your Kick channel slug (optional Chatroom ID). | Optional `Kick Access Token` in `.env`. |

- **Smart responder &amp; commands:** filters spam/duplicates and blocks prompt-injection attempts; answers `@rooki` mentions, board/eval/opening questions, legal-move checks, and streamer commands (`!rooki clip`, `stats`, `hint`, `hype`, `roast`, `evil`, `normal`).
- **Per-viewer SQLite memory** (`data/rooki_memory.sqlite3`): platform-scoped profiles (`platform:id`) with immediate viewer opt-out/forget (`!rookimemory off`, `!rookimemory on`, `!rookiforget`), retention pruning, sensitive-data filtering, and a creator **Viewer Profiles** inspector in **Health &amp; Memory**.
- **Optional Fact-Grounded LLM** (`llm_commentary.py`): works with local [Ollama](https://ollama.com/) (`http://127.0.0.1:11434/v1`) or any OpenAI-compatible HTTP endpoint — validated structured output, grounded strictly on verified chess facts, zero action execution, short timeout, and **100% deterministic offline fallback**.
- **Built-in Offline Chat Simulator:** test viewer comments, mod commands, and voice responses before going live.

---

## Expressive Voice &amp; Optional Stockfish

- **Neural Voice *(Tier 1, Recommended)*:** free Microsoft Neural TTS via `edge-tts`, defaulting to natural young-adult **`en-US-AvaMultilingualNeural`** at `0.0st` pitch shift with clause-aware emotional prosody (`voice_prosody.py`).
- **Offline Fallback *(Tier 2)*:** warm local Windows SAPI synthesis with zero internet required.
- **Offline Voice Commands *(Optional)*:** extract `vosk-model-small-en-us-0.15` into `data/` and say **“Hey Rooki”** (or press **F2**) for echo-guarded commands (`pause`, `resume`, `rescan`, `status`, `explain move`, `evaluation`, `last move`, `approve move`, `reject move`, `mute`, `unmute`, `I am white/black`, **`emergency stop`**).
- **Stockfish *(Optional)*:** place Stockfish in `./stockfish/` or browse in **Setup &amp; Voice**. Without Stockfish, Rooki falls back to her local alpha-beta `StrategicBrain`.

---

## CLI Entry Points

| Command | Purpose |
|---|---|
| `rooki` / `python -m rooki` | Launch the Royal Plum Desktop Control Center |
| `rooki-play` / `python -m rooki --play` | Launch the built-in Practice Board vs Rooki |
| `python -m rooki --puzzles` | Launch Tactical Chess Puzzle Trainer |
| `python -m rooki --vision-target` | Launch Practice Board in clean Vision Target mode |
| `rooki-vision` / `python -m rooki.vision` | Launch live Screen Vision Companion |
| `rooki-setup` / `python -m rooki.setup_wizard` | Guided first-time setup &amp; auto-discovery |
| `rooki-check` / `python -m rooki.diagnostics` | Privacy-safe system preflight (20 checks) |
| `python -m rooki.stream_smoke` | Offline chess → personality → OBS → checkpoint smoke test |
| `python -m rooki.calibrate --image <file>` | Interactive auto-detecting piece theme calibrator |
| `python -m rooki.notebook --help` | Inspect, search, export, or delete local memory |

---

## Safety &amp; Privacy

- **Permitted environments only:** screen automation is strictly intended for local practice boards, analysis boards, and environments that explicitly permit automation. Never automate rated games against unsuspecting humans or bypass platform fair-play controls.
- **Verification before action:** every move passes `ActionGuard` and `EmergencyStopController` checks, with independent post-move verification. Generated LLM text cannot execute shell commands, alter settings, or pick illegal moves.
- **Local-first &amp; private:** `.env`, `data/`, and `logs/` remain ignored by Git. Secrets are never saved in `settings.json` or logged, and local memory can be exported or wiped at any time.

---

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Character Bible](docs/CHARACTER_BIBLE.md)
- [Configuration](docs/CONFIGURATION.md)
- [Security &amp; Privacy](docs/SECURITY.md)
- [Testing &amp; Quality](docs/TESTING.md)
- [Changelog](CHANGELOG.md)
- [License (All Rights Reserved)](LICENSE)
- [IP &amp; Asset Ownership Notice](NOTICE.md)
- [Vulnerability &amp; Brand Protection Policy](SECURITY.md)

## Copyright &amp; Character Ownership

**Copyright &copy; 2026 ZRayce. All Rights Reserved.**  
Rooki's source code, name (`ROOKI`, `ROOKI.exe`, `Evil Rooki`), Royal Chess Academy design, 16 VTuber sprites, and editorial banners are proprietary works — **not open source**. Viewing this repository does not grant permission to copy, redistribute, re-upload, monetize, scrape for AI training, or create derivative forks. Every avatar PNG is sealed with an invisible forensic ownership mark, embedded PNG copyright chunk, and SHA-256 fingerprint verifiable via `python -m rooki.integrity`. See [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md).

---

<table align="center">
  <tr>
    <td align="center">
      <img src="src/rooki/assets/avatar/rooki_icon.png" alt="Rooki.exe Icon" width="76">
    </td>
    <td>
      <strong>See you on the board.</strong><br>
      <sub>ROOKI.exe v2.4.0 &middot; Built with Python, OpenCV, python-chess, Stockfish &amp; caffeine.</sub>
    </td>
    <td align="center">
      <img src="src/rooki/assets/avatar/rooki_cry.png" alt="Rooki Cry" width="58">
      <img src="src/rooki/assets/avatar/rooki_angry.png" alt="Rooki Angry" width="58">
      <img src="src/rooki/assets/avatar/rooki_surprised.png" alt="Rooki Surprised" width="58">
    </td>
  </tr>
</table>
