# Security & Brand Protection Policy

## 1. Reporting Security Vulnerabilities

Please **do not** disclose security vulnerabilities, credential leaks, or safety bypasses in public GitHub issues.

- Preferred path: use **GitHub Private Vulnerability Reporting** under the **Security** tab of `ZRayce/Rooki-AI-ChessPlayer` (or contact **@ZRayce** directly on GitHub).
- Include: affected version/commit, clear reproduction steps, potential impact, and any suggested mitigation.

## 2. Credentials & Local Privacy

- Secrets (`TWITCH_ACCESS_TOKEN`, `YOUTUBE_API_KEY`, `YOUTUBE_ACCESS_TOKEN`, `KICK_ACCESS_TOKEN`, `LICHESS_BOT_TOKEN`, `ROOKI_LLM_API_KEY`, `OBS_WS_PASSWORD`) must **only** live in your local `.env` file (git-ignored) and must **never** be committed.
- Runtime databases, calibrations, and logs live in `data/` and `logs/` (git-ignored).
- Never disable `ActionGuard` or `EmergencyStopController` (`Ctrl+Shift+Esc`) for live capture sessions.

## 3. Asset Provenance & Tamper Detection

Run the built-in local integrity verifier at any time:

```powershell
python -m rooki.integrity
```

This checks the SHA-256 manifest (`src/rooki/assets/avatar/MANIFEST.sha256`), embedded PNG `tEXt` copyright chunk, and invisible forensic pixel watermark across all 17 avatar PNGs without touching the network.

## 4. Unauthorized Copies, Scraping, & Impersonation

All source code, character designs, sprites, and promotional banners are **All Rights Reserved** — see [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md). Unauthorized clones, re-uploads, commercial forks, dataset scraping, or VTuber impersonation accounts may be subject to takedown requests (including GitHub DMCA removal notices).

For architecture-level safety boundaries (`ActionGuard`, prompt-injection defenses, fair-play limits), see [docs/SECURITY.md](docs/SECURITY.md).
