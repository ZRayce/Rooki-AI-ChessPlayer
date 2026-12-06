# Rooki configuration

Rooki reads optional local settings from a `.env` file in the project root.
No extra package is required.

## First-time setup (Windows PowerShell)

From the repository folder:

```powershell
Copy-Item .env.example .env
notepad .env
```

Fill in only the integrations you intend to use:

- `LICHESS_BOT_TOKEN`: private Lichess Bot API token with `bot:play` scope.
- `STOCKFISH_PATH`: full path to the Stockfish executable used for post-game review.
- `ROOKI_VOSK_MODEL`: extracted local Vosk model directory.
- `TWITCH_CLIENT_ID`, `TWITCH_ACCESS_TOKEN`, `TWITCH_CHANNEL`: Twitch chat connection.

The application reads the file when its entry point starts. Existing PowerShell environment
variables take precedence over values in `.env`, so temporary overrides remain possible.

## Cute local streamer voice (zero TTS API cost)

Rooki's speech output uses `pyttsx3` and voices already installed on Windows. It does **not**
send text or audio to a cloud TTS provider and has no per-character fee. By default it tries
common feminine Windows voices (for example Microsoft Zira or Jenny), then falls back to the
system's first installed voice if none is available.

In `.env`:

```dotenv
ROOKI_TTS_VOICE=
ROOKI_TTS_RATE=188
ROOKI_TTS_VOLUME=0.95
```

Leave the voice blank for automatic selection, or set it to part of an installed voice name/ID.
For example, use `ROOKI_TTS_VOICE=Zira` if that voice is installed. A more natural/cute voice
depends on which Windows voices are installed; Rooki cannot create a new high-quality voice from
a missing system voice without adding a separate voice model/service. Rate and volume can be
adjusted locally.

Install voice support with `pip install -e ".[voice]"`. Vosk speech recognition is also local.

## LLM cost and temperature

The current v1.0 personality lines are deterministic Python dialogue: **there is no LLM API call**
for routine speech, move reactions, or chat prompts. Lichess and Twitch still use their own APIs
for game/chat connectivity, but those are not text-generation calls.

Future conversational-model integration is opt-in (`ROOKI_LLM_ENABLED=false` by default).
The conservative starting temperature is `0.85` for playful but reasonably coherent replies,
with a 120-token output cap. These are configuration defaults only; no LLM provider is called
until a future model adapter is explicitly implemented and enabled. Temperature controls
randomness, not voice pitch or TTS sound.

## Screen-first practice play (v1.2)

The primary gameplay path uses the selected browser window, calibrated piece recognition and guarded local mouse control. It does not need Lichess or Chess.com API credentials.

```powershell
python -m rooki.diagnostics
python -m rooki.vision --samples data/piece_samples.json --auto-play --play-as top
```

Rooki attempts conservative automatic board localization first; drag a board rectangle manually if needed. Calibrate each piece theme, then combine profiles by repeating `--samples data/theme-a.json --samples data/theme-b.json`. The default strategy uses a small alpha-beta search; Stockfish remains the stronger post-game coach. Session checkpoints are written to `data/rooki_session.json` unless disabled with `--no-checkpoint`. The stale-frame watchdog pauses controls if the captured window stops updating. Promotion uses q/r/b/n keyboard selection where supported by the chess UI and must be visually verified. The top seat is Rooki by default when the human is at the bottom. Press `P` to pause, `U` to resume, `T` to re-sync, and `Q` to quit. Use only practice/analysis boards where automation is permitted; never automate rated human games.

The older optional Lichess adapter remains available separately with `python -m rooki.lichess_bot --overlay`. Omit `--twitch` if Twitch is not configured. Add `--voice-model models\\vosk-model-small-en-us-0.15` to explicitly enable the Vosk microphone listener.

## Secret handling

- Keep `.env` private. It is ignored by Git.
- Never paste tokens into chat, screenshots, issue reports, or commits.
- The example file contains empty placeholders only.
- Rotate a token immediately if it is accidentally exposed.


## Expressive streamer reactions

Rooki uses deterministic mood tags for excited captures, dramatic checks, smug castling,
victory, heartbreak, curiosity and shy draws. The local TTS worker changes speaking rate
slightly for each mood; it does not call a voice API or synthesize a new voice. The OBS
overlay mirrors the mood with an animated emoji avatar. Blunder commentary is exposed as
an explicit reaction for a trusted caller to use only after a move has actually been
identified as a blunder; Rooki does not pretend to detect engine-certified blunders by
guessing.


## Lichess trusted challengers

Run `python -m rooki.lichess_bot --overlay` in a normal terminal. On first launch, Rooki prompts for one or more separate Lichess usernames and stores them in `data/lichess_allowlist.json`. The file is local and ignored by Git. Later launches do not prompt again. Add another trusted account with `--allow-user USERNAME`; the new account is merged into the saved list. Use `--allowlist-file PATH` to choose a different local file. If the saved file is missing or invalid, Rooki fails closed rather than accepting challenges from everyone.
\n\nRun `python -m rooki.stream_smoke` for an offline end-to-end check of legal move planning, personality output, the local OBS overlay, and checkpoint restore. It does not contact Twitch or a chess website.\n

### Capture reconnect and checkpoint validation

Use `--reconnect --window-title "Chrome"` to retry capture when the selected practice window closes or the capture session errors. The retry delay grows exponentially from one second to a 30-second cap. Press Ctrl+C to stop. This reconnects the capture process; it does not bypass site login, anti-bot controls, or automatically solve an ambiguous board. Checkpoint restoration is accepted only when the visible piece placement, requested side-to-move (`--turn`), and selected window title match the saved session.
