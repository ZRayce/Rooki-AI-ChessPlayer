# Changelog

## Unreleased (v2.4 Candidate — Phase 1: Living Avatar + Event System, Phase 2: Dynamic Personality, Viewer Memory & Stream Director)
- **Priority Bounded Event Bus (`core/event_bus.py`):** Upgraded `RookiEvent` (UUID4 `event_id`, monotonic `occurred_at`, `priority`, `expires_at`, `schema_version`, `dedupe_key`, `coalesce_key`, secret/raw-bytes redaction) and `EventBus` (bounded priority queue, coalescing, deduplication, expiry dropping, exception isolation, metrics, graceful shutdown).
- **Audio-Reactive RMS Lip-Sync (`lipsync.py`, `voice.py`, `avatar_assets.py`, `assets/avatar/rooki_mouth_half.png`):** Replaced fixed 140 ms mouth toggling with 3-state (`closed`, `half_open`, `wide_open`) RMS loudness analysis with EMA smoothing, noise floor, dual-threshold hysteresis, real playback PCM envelope tracking, and immediate reset on stop/interruption/error.
- **2.5D Avatar Director & Bounded Canvas Effects (`avatar_director.py`, `stream_overlay.py`):** Added validated `AvatarState`, frame-rate-independent `dt`-clamped damped spring physics, capped Canvas particle effects mapped strictly from verified events, hidden-tab pause, `prefers-reduced-motion`, and `?low_effects=1` mode.
- **Normal & Evil Rooki Profiles (`personality_profiles.py`, `personality.py`, `app.py`):** Added configurable Normal & Evil Rooki personas with vocal rate/pitch deltas, crimson-violet aura, distinct playful/theatrical phrasing, timed Evil mode auto-expiry back to Normal, identical safety enforcement in both modes, and 1-click Studio controls.
- **Provider-Neutral Fact-Grounded LLM Commentary (`llm_commentary.py`):** Added `LLMProvider` / `HttpLLMProvider` (local Ollama + OpenAI-compatible HTTP) + `CommentaryPlanner` with strict JSON contract validation, verified-move grounding, code/shell/SQL/URL rejection, short timeouts, stale-context discard, concurrency bounds, metrics, and 100% deterministic offline fallback.
- **Platform-Scoped Per-Viewer Memory (`memory.py`, `chat_responder.py`, `app.py`):** Added additive SQLite tables (`viewer_profiles`, `viewer_interactions`, `viewer_rivalries` with FKs & indexes), `!rookimemory off`/`on`, `!rookiforget`, sensitive-attribute rejection, retention pruning, safe returning-viewer greetings, and a Creator Viewer Profiles inspector/delete dialog in **Health & Memory**.
- **Zero-Dead-Air Stream Director & Preemption (`stream_director.py`, `commentary_scheduler.py`):** Added deterministic silence-aware ambient candidate scoring, creator-speech preemption, 10-minute ambient rate caps, Quiet Mode toggle, uncertain-board chess-claim blocking, stale-revision invalidation, and Emergency Stop override.
- **Validated Configuration & Diagnostics (`settings.py`, `diagnostics.py`, `.env.example`):** Added startup range validation (`RookiSettings.validate()`), updated `.env.example`, and expanded `rooki.diagnostics` for all 10 sprites and v2.4 subsystems.

## 2.3.0 — Tactical Puzzles, Chat Move Voting, XP/Achievements, Live OBS `/board` & VTuber Soundboard
- **Tactical Chess Puzzle Trainer (`puzzles.py`):** Added 16 python-chess-verified puzzles (Mate in 1/2, Back-Rank Mates, Smothered Mate, Anastasia's Mate, Opera Game, Forks, Skewers, Queen Sacrifices) with hints, streaks, Rooki coaching, and 1-click **🧩 Tactical Puzzles** launcher.
- **XP, Level-Up, Streaks & Achievements (`memory.py`):** Added local SQLite progression (`xp_to_level`, win streaks, puzzles solved, and 9 unlockable achievement badges) shown in Practice Board, Control Center, and OBS `/overlay`.
- **Viewer 'Chat Votes Next Move' (`chat_poll.py`):** Added live legality-verified move voting for Twitch, YouTube Live, Kick, and Simulator with real-time standings on OBS `/overlay` and 1-click **🗳 Vote** button on the Practice Board.
- **OBS Live Chessboard Browser Source (`/board`):** Added clean borderless live chessboard + vertical eval bar widget (`http://127.0.0.1:8765/board`) synced from both Practice Board and Screen Vision, with 1-click Copy URL in **🎬 OBS & VTuber Studio**.
- **Move Replay Scrubbing & FEN/PGN Import (`practice_board.py`):** Added `⏮ ◀ ▶ ⏭ Live` game scrubbing and **📥 FEN/PGN** position/game loader.
- **Offline VTuber Stream Soundboard (`sound_fx.py`, `app.py`):** Added synthesized `sparkle`, `hype`, `blunder_trombone`, `drumroll`, and `level_up` soundboard buttons inside **🎬 OBS & VTuber Studio** that trigger matching Rooki VTuber reactions.

## 2.2.0 — Effortless Solo Mode, OBS & VTuber Studio, Chess Clocks & Skill Levels
- **Control Center (`app.py`) — Built for Both Streaming & Solo Play:**
  - Added 1-click **🎮 Play Solo vs Rooki (Not Streaming)** (zero OBS/chat clutter) and **📡 Go Live Stream Chess** right on Tab 1 with inline Skill, Clock, Board Theme, and Wooden SFX controls plus live top-bar status pills (`Board Calibrated`, `Voice Mode`, `OBS Live`).
  - Added dedicated **🎬 OBS & VTuber Studio** tab with 1-click **Start/Stop OBS Server**, **OBS Theme** picker (`neon`, `cozy`, `minimal`), **1-click Copy URL** buttons with recommended OBS dimensions (`/avatar`, `/overlay`, `/captions`), live blinking VTuber stage, mood trigger buttons, and a **Live Stream Shoutout / VTuber Puppet** box!
- **Practice Board (`practice_board.py`) & Brain (`move_selector.py`):**
  - Added 6 human-friendly Skill Levels (`beginner` ~800, `casual` ~1200, `club` ~1600, `master` ~2100, `max`, `auto`), optional Chess Clocks (`unlimited`, `3+2`, `5+0`, `10+0`, `15+10`), 3× supersampled smooth chess pieces + `lichess_wood` theme, synthesized wooden chess Sound FX (`sound_fx.py`), captured material tracker, **💡 Hint** arrow, **Ask Rooki** text bar (zero mic required!), scrollable Move List + Copy PGN, Visual Post-Game Coach window, and keyboard shortcuts (`H`, `F`, `Ctrl+Z`, `Ctrl+N`, `Esc`).
- **2D VTuber, Voice & Overlays (`avatar_assets.py`, `voice.py`, `stream_overlay.py`):**
  - Added pixel-aligned `rooki_blink.png` natural auto-blinking, smooth premultiplied-alpha anti-aliased Tk sprite loader, chess SAN speech pronunciation polish (`Nxf3+` -> `"Knight takes f3, check!"`), OBS overlay themes (`?theme=neon|cozy|minimal`), live animated voice waveform equalizer bars, and live chess clock badges.

## 2.1.0 — 2D Anime Rook VTuber, Cute Girl Voice & Automatic Board Snap
- **2D Anime Rook-Inspired VTuber Character:**
  - Added custom transparent RGBA 2D anime VTuber sprite pack (`src/rooki/assets/avatar/rooki_{idle,happy,smug,surprised,icon}.png`) featuring lavender twin-tails, white & black chess rook hair clips, rook battlement crown, checkered streamer jacket, and purple headset.
  - Upgraded `/overlay` and `/avatar` OBS browser sources with real-time speaking lip-sync, breathing/bounce/shock CSS motion, and mood sparkles; wired the live reactive 2D VTuber into the Floating Live HUD, Practice Board sidebar, and Control Center (**2D VTuber Preview**).
- **Cute Anime Girl Voice Engine (`voice.py`):**
  - Added 2-tier girl voice synthesis: optional free Microsoft Neural girl voices via `edge-tts` (`en-US-AnaNeural`, `en-GB-MaisieNeural`, `en-US-AriaNeural`, etc.) with WinMM MCI instant interrupt, PLUS automatic offline NumPy pitch/formant lift (`+2.8` semitones configurable in **Setup & Devices**) for local Windows SAPI fallback.
- **Eyes & Auto-Calibration Upgrade:**
  - Added internal 7-line checkerboard grid snapping (`_snap_to_internal_grid`) in `board_detection.py` so outer dark borders/padding (e.g. Lichess frames) snap cleanly to the exact 8x8 playing grid.
  - Added safe Move-1 automatic orientation detection (`detect_start_orientation`) in `vision.py` and 1-click **Auto-Calibrate Move-1 Pic** in the Control Center.

## 2.0.0 — Complete Modular AI Chess Streamer Blueprint
- **Eyes (Major Reliability Fix):**
  - Replaced background-sensitive CLAHE+HOG matching with a two-stage background-invariant piece recognizer (local square-border background estimation -> empty/dot occupancy gate -> background-subtracted shift-tolerant silhouette NCC + silhouette HOG + foreground-only interior luminance). Fixes empty-square JPEG noise false rejections and light-vs-dark square sample dilution.
  - Upgraded `board_detection.py` with 8x8 checkerboard periodicity & square-parity verification (`grid_score`) and outer-border snapping; rejects non-board UI panels.
  - Fixed a critical castling desync bug in `legal_moves.py` where `board_from_recognition` initialized zero castling rights; added promotion-aware piece-count validation and human-readable validation reasons.
  - Hardened Move-1 bootstrap (`create_start_position_profile`) to verify both occupancy and White/Black luminance polarity (rejecting inverted orientation).
  - Upgraded `rooki.calibrate` with automatic board detection, live visual coverage HUD, `Z` undo, and leave-one-out self-evaluation on save.
  - Added sanitized board-only diagnostics export (`vision_diagnostics.py`).
- **Brain:**
  - Added hardened `StockfishEngine` UCI manager with crash recovery and perspective-labeled evaluations (`+0.45 (White)` / `Mate in 2 (White)`).
  - Added `chess_understanding.py` (curated ECO opening book, hanging pieces, forks, pins, passed pawns, open files, plain-English move explanations).
  - Added `MoveSelector` implementing all 6 playing styles (`learning`, `casual`, `competitive`, `deep_analysis`, `entertainer`, `challenge`) with seamless local fallback.
  - Upgraded `review.py` with detailed key moments, opening identification, recurring themes, and local fallback when Stockfish is absent.
- **Hands & Local Practice Surface:**
  - Added `MoveExecutionStateMachine` (`move_executor.py`) enforcing independent post-move verification and emergency stop checks.
  - Added Windows per-monitor DPI awareness and minimized/closed window guards in `mouse_control.py`.
  - Built `rooki.practice_board` (`rooki-play`): interactive 4-theme Tkinter chessboard for instant play vs Rooki OR permitted local Vision Target testing.
- **Core & Safety:**
  - Added typed `EventBus` (with secret redaction), `RookiStateMachine` (8 operating modes), `EmergencyStopController` (with `Ctrl+Shift+Esc` global hotkey), `ActionGuard`, and persistent non-secret `RookiSettings` with Stockfish/Vosk/profile auto-discovery.
- **Voice, Personality & Memory:**
  - Added `TTSProvider` abstraction, interruptible `SpeechOutput` with echo-guarding, microphone enumeration, and expanded voice commands (`emergency_stop`, `rescan`, `approve_move`, `explain_move`, `evaluation`, `last_move`, `mute`, `unmute`).
  - Added `CommentaryScheduler` (priority, cooldowns, deduplication, staleness expiry), 10-state `EmotionState`, honest uncertainty admissions, verified Q&A, and `docs/CHARACTER_BIBLE.md`.
  - Added user preferences, recurring mistake patterns, training focus, game listing/deletion, JSON export, and full wipe to `RookiMemory` and `rooki.notebook`.
- **Stage & Easy Setup:**
  - Upgraded OBS overlay with custom animated reactive SVG Rooki avatar and dedicated `/overlay`, `/avatar`, `/captions`, `/state` endpoints; fixed proxy-safe loopback checks.
  - Added optional OBS WebSocket v5 adapter (`obs_integration.py`) and rate-limited/moderated `ChatModerationGuard` in `twitch_chat.py`.
  - Built unified Desktop Control Center (`rooki` / `rooki.app`), upgraded Live HUD (`floating_controls.py`), guided setup wizard (`rooki-setup`), `setup_rooki.ps1`, `Launch_Rooki.bat`, and `scripts/launch_rooki.ps1`.
