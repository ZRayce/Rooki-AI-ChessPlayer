# Security, Privacy, and Fair-Play Policy

## Fair-Play & Automation Boundaries
- Rooki's screen vision and mouse control are designed **solely** for local practice boards (including Rooki's built-in `rooki-play --vision-target`), analysis boards, and environments that explicitly permit automation.
- Rooki must **never** be used to automate rated games against unsuspecting human opponents or to circumvent platform fair-play, anti-bot, or anti-cheat mechanisms.

## Desktop Safety Controls
- **Emergency Stop (`EmergencyStopController`):** Operates independently of Stockfish and vision loops. Triggerable via the red `E-STOP` button, voice command *"emergency stop"*, or global hotkey `Ctrl+Shift+Esc`. Immediately halts pending moves, disarms mouse control, and interrupts speech.
- **Precondition Gate (`ActionGuard`):** Every live move verifies: not emergency-stopped, not paused, permitted environment, allowed operating mode (or explicit approval in Assisted Play), active non-minimized window, fresh capture watchdog, valid board geometry, verified & synchronized position, and legal move for Rooki's side.
- **Post-Move Verification:** `MoveExecutionStateMachine` never reports success until the resulting board position is independently confirmed.

## Privacy & Secret Handling
- Secrets (`STOCKFISH_PATH` is local path, while `TWITCH_ACCESS_TOKEN`, `TWITCH_CLIENT_ID`, `LICHESS_BOT_TOKEN`, `OBS_WS_PASSWORD`) live exclusively in environment variables or `.env` (gitignored).
- `data/settings.json` stores only non-secret user preferences.
- `SecretRedactionFilter` (`logging_setup.py`) and `EventBus` (`core/event_bus.py`) strip bearer tokens, OAuth tokens, and credential keys before writing logs or diagnostic exports.
- Diagnostic exports (`vision_diagnostics.py`) save only the cropped 8x8 board area, never surrounding private desktop content.
- Local memory (`data/rooki_memory.sqlite3`) can be inspected, exported to JSON, selectively deleted, or completely cleared from the Control Center or `python -m rooki.notebook`.

## Untrusted Stream Chat
- Public chat messages are treated strictly as untrusted data.
- `ChatModerationGuard` enforces per-user & global rate limits, blocklists, term filters, and moderator mute.
- Chat commands are restricted to read-only chess queries for viewers and pause/resume/mute for broadcasters/moderators — chat can never execute shell commands or desktop actions.
