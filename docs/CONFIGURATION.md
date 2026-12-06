# Rooki configuration

Rooki can read optional local settings from a `.env` file in the project root.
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
The loader does not execute shell syntax or expand variables.

## Launch

```powershell
python -m rooki.diagnostics
python -m rooki.lichess_bot --allow-user YOUR_CHALLENGER_USERNAME --overlay --twitch
```

Omit `--twitch` if Twitch is not configured. Add `--voice-model models\vosk-model-small-en-us-0.15`
to explicitly enable the Vosk microphone listener.

## Secret handling

- Keep `.env` private. It is ignored by Git.
- Never paste tokens into chat, screenshots, issue reports, or commits.
- The example file contains empty placeholders only.
- Rotate a token immediately if it is accidentally exposed.
