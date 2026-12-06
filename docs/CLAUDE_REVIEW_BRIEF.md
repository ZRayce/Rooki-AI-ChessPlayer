# Claude review brief — Rooki AI Chess Streamer

Please perform a thorough engineering review of this repository. Review the entire tracked project, not only the recent vision changes. Do not make code changes yet; return findings and a prioritized implementation plan first.

## Product goal

Rooki is a Windows desktop chess streamer/companion. The primary play path captures a browser/app window, finds an 8x8 chessboard, recognizes the pieces, validates positions with python-chess, chooses moves locally, and uses guarded mouse input on permitted local practice/analysis boards. It also has a floating Tk control panel, local TTS, Vosk voice commands, personality dialogue, strategy, memory, and OBS/Twitch-related modules.

The user reports that Rooki sometimes recognizes the board but hallucinates piece placements or moves — e.g. it appears to see a rook on a1 when no rook should be there. This is the highest-priority issue. Do not assume board-boundary detection confidence means piece-recognition accuracy.

## Recent branch changes to review

Branch: `feature/vision-confidence-and-live-hud`

Recent changes:
- Piece recognition now measures HSV color in the central part of a square instead of letting board-square background dominate the colour histogram.
- Recognition thresholds are more conservative; incomplete one-class profiles and ambiguous top-class matches are rejected.
- Predictions now expose best/runner-up distances, class margin and top alternatives.
- Vision diagnostics show the nearest uncertain class and distance/margin rather than presenting the distance as a probability.
- `crop_squares` now returns actual algebraic square names and accepts board orientation; vision uses these mapped square names directly instead of duplicating coordinate conversion.
- The floating panel now has dedicated live fields for board status, opponent's last detected move, Rooki's move, commentary, microphone status and recent move history.
- Vosk startup/listening/error status is surfaced to the main loop; listener exceptions should no longer disappear silently.
- Added tests for ambiguous/partial recognition, orientation-aware crops and live panel state.

## Specific high-priority review tasks

1. **Vision accuracy / false positives**
   - Trace the full capture → board localization → square crop → piece classifier → board validation → temporal tracking → move inference pipeline.
   - Identify why an empty or occupied square could be misclassified as a rook (especially a1), including calibration data quality, square-background bias, board margins, antialiasing, piece themes, color/contrast, scaling, and orientation.
   - Evaluate whether current HOG + HSV nearest-neighbour is adequate. Compare sensible alternatives: foreground segmentation, square-background normalization, template ensembles, classical CV, or a lightweight detector trained on labelled board crops.
   - Propose measurable confidence calibration using a held-out dataset, not arbitrary percentages. Clearly distinguish classifier distance, class margin, and calibrated probability.
   - Recommend a safe abstention policy: uncertain squares must never become confident pieces or trigger a move.
   - Check whether the first trusted baseline position can accept a plausible but wrong piece placement before any legal-transition history exists.
   - Inspect whether board recognition can accidentally use a board border or coordinates as part of a square crop.

2. **Move inference and legal-state checks**
   - Verify the tracker cannot invent a move from an ambiguous visual state.
   - Test single-ply and two-ply recovery, captures, castling, en passant, promotions, orientation flips, and turn synchronization.
   - Recommend stronger position-level consistency checks that do not reject legitimate promoted-piece positions.
   - Check for races between recognition, mouse execution, and expected-position verification.

3. **Windows capture and UX**
   - Review WGC capture lifecycle, window selection, board localization, preview overlap, and mouse coordinates.
   - Review the floating panel layout, thread safety, readiness gating, and all button handlers.
   - Ensure the user can see why Start Game is disabled and why Rooki paused.
   - Check live move/commentary/history and voice diagnostics for stale or misleading information.

4. **Voice**
   - Review Vosk wake phrase and F2 flow, audio queue overflow, keyboard hotkey cleanup, microphone selection, thread exceptions, and stop behavior.
   - Verify command transcripts are visible or diagnosable, and that the UI never reports listening after the listener has failed.

5. **Whole-project engineering**
   - Review architecture, typing, error handling, dependencies, packaging, security/privacy, Windows compatibility, docs, and tests.
   - Identify dead code, duplicated logic, stale version metadata, untracked/ignored data assumptions, and missing CI coverage.
   - Check whether the current tests exercise the most failure-prone paths and propose synthetic image fixtures plus a repeatable real-board validation dataset.

## Expected response format

Return:
- Critical bugs (with file/function and concrete failure scenario)
- High-priority risks
- Medium/low-priority cleanup
- A prioritized roadmap with dependencies and acceptance criteria
- Exact new tests needed
- Any architectural change you recommend, with trade-offs
- A list of things that cannot be validated without the user's Windows machine, webcam/screen capture, or their private calibration samples

Do not claim to have run Windows GUI tests unless you actually did. Do not invent benchmark results. Do not automate rated human games or recommend bypassing chess-site anti-cheat/fair-play controls; testing must use local practice/analysis boards or explicitly permitted environments.

## Important constraints

- Never request or reproduce API tokens, passwords, private screenshots, or private account information.
- The repository archive intentionally does not include the user's local Vosk model, Stockfish binary, private screenshots, local calibration JSON, or local session/database files. Ask for sanitized sample images only if truly necessary.
- Treat the current implementation as work in progress. The user's priority is reliable eyes and trustworthy move reporting before stronger chess strategy.
