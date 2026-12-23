# Intellectual Property & Asset Ownership Notice

**ROOKI.exe — Copyright (c) 2026 ZRayce. All Rights Reserved.**

## Protected Original Assets

The following assets are proprietary original works of ZRayce and are **not** open source:

- **Character Identity & Naming:** `ROOKI`, `ROOKI.exe`, `Evil Rooki`, `TALENT NO. R-001`, and the Royal Chess Academy outfit design (amethyst-inlaid rook-castle crown with gold chain, gold-piped obsidian-plum blazer, rook hairpins with ribbon bows, rook-emblem headphones).
- **2D VTuber Sprite Pack (`src/rooki/assets/avatar/*.png`):** All 16 V3 512×512 transparent RGBA sprites plus `rooki_icon.png`. Each PNG carries:
  - an embedded invisible forensic ownership mark (`ROOKI-OWNED:ZRayce:2026`) inside opaque foreground pixels (verified with CRC-16 via `python -m rooki.integrity`),
  - an embedded PNG `tEXt` copyright chunk, and
  - a recorded SHA-256 fingerprint in `src/rooki/assets/avatar/MANIFEST.sha256`.
- **Editorial Press-Kit Banners (`docs/assets/*.png`):** All 5 promotional banners rendered for `README.md`.
- **Original Source Code & Prompts:** All modules under `src/rooki/`, UI theme design system, commentary libraries, and configuration templates written for this project.

## Third-Party Components

This repository does **not** relicense third-party dependencies. External libraries installed separately remain under their own licenses, including:

- `python-chess` (GPL-3.0+)
- `Stockfish` (GPL-3.0, optional external binary — never bundled in this repo)
- `OpenCV` (`opencv-python`, Apache-2.0)
- `NumPy` (BSD-3-Clause)
- `Vosk` (Apache-2.0, optional external model — never bundled in this repo)
- `edge-tts` / Microsoft Neural TTS voices (subject to respective package and service terms)

## Reporting Unauthorized Copies or Impersonation

If you see Rooki's artwork, sprites, branding, or codebase re-uploaded or impersonated without written permission from **ZRayce**, please report it via GitHub's Copyright / DMCA process or open a private report through the repository owner profile at `https://github.com/ZRayce`.
