"""Shared 2D Anime Rook VTuber sprite loader with smooth anti-aliased resizing."""
from __future__ import annotations

import base64
from pathlib import Path

import cv2
import numpy as np


AVATAR_ASSETS_DIR = Path(__file__).resolve().parent / "assets" / "avatar"

AVATAR_SPRITE_FILES: dict[str, str] = {
    "idle": "rooki_idle.png",
    "happy": "rooki_happy.png",
    "mouth_half": "rooki_mouth_half.png",
    "smug": "rooki_smug.png",
    "smug_half": "rooki_smug_half.png",
    "smug_talk": "rooki_smug_talk.png",
    "surprised": "rooki_surprised.png",
    "blink": "rooki_blink.png",
    "wink": "rooki_wink.png",
    "excited": "rooki_excited.png",
    "blush": "rooki_blush.png",
    "cry": "rooki_cry.png",
    "angry": "rooki_angry.png",
    "evil": "rooki_evil.png",
    "evil_half": "rooki_evil_half.png",
    "evil_talk": "rooki_evil_talk.png",
}

ALLOWED_AVATAR_FILES = frozenset({*AVATAR_SPRITE_FILES.values(), "rooki_icon.png"})


def sprite_key_for_emotion(
    emotion: str,
    *,
    speaking: bool = False,
    mouth_open: bool = False,
    mouth: str | None = None,
    blinking: bool = False,
    winking: bool = False,
    profile: str = "normal",
) -> str:
    """Map Rooki's emotion, 3-state lip-sync mouth, blink/wink, and profile to her 16 anime sprites.

    Supports both the v2.4 three-state audio-reactive `mouth` (`closed`, `half_open`,
    `wide_open`) and legacy `mouth_open: bool` callers, plus dedicated smug/evil talk frames.
    """
    key = (emotion or "amused").strip().casefold()
    resolved_mouth = mouth if mouth in {"closed", "half_open", "wide_open"} else (
        "wide_open" if (speaking and mouth_open) else "closed"
    )
    is_open = speaking and resolved_mouth != "closed"
    is_evil = (profile or "normal").strip().casefold() == "evil"

    if key in {"surprised", "dramatic"}:
        return "surprised"
    if key in {"angry", "frustrated"}:
        return "angry"
    if key in {"cry", "heartbreak", "disappointed"}:
        return "cry"
    if key in {"excited", "victory", "celebrating"}:
        if is_evil:
            if speaking and resolved_mouth == "wide_open":
                return "evil_talk"
            if speaking and resolved_mouth == "half_open":
                return "evil_half"
            return "evil"
        return "excited"
    if key == "wink":
        return "wink" if not is_open else "happy"
    if key in {"blush", "shy"}:
        if speaking and resolved_mouth == "wide_open":
            return "happy"
        if speaking and resolved_mouth == "half_open":
            return "mouth_half"
        return "blush"

    # Dedicated Evil Rooki trio (ruby-crimson eyes + plum-wine hair + full 3-state lip-sync)
    if is_evil:
        if blinking and not is_open:
            return "blink"
        if speaking and resolved_mouth == "wide_open":
            return "evil_talk"
        if speaking and resolved_mouth == "half_open":
            return "evil_half"
        return "evil"

    if blinking and not is_open:
        return "blink"
    if winking and not is_open and key not in {"thinking", "curious"}:
        return "wink"

    if key in {"thinking", "curious", "smug", "confident"}:
        if speaking and resolved_mouth == "wide_open":
            return "smug_talk"
        if speaking and resolved_mouth == "half_open":
            return "smug_half"
        return "smug"
    if speaking and resolved_mouth == "wide_open":
        return "happy"
    if speaking and resolved_mouth == "half_open":
        return "mouth_half"
    return "idle"


def resize_rgba_premultiplied(img_bgra: np.ndarray, size: int) -> np.ndarray:
    """Downscale an RGBA/BGRA sprite cleanly using premultiplied-alpha INTER_AREA."""
    if img_bgra.shape[0] == size and img_bgra.shape[1] == size:
        return img_bgra
    if img_bgra.ndim == 3 and img_bgra.shape[2] == 4:
        alpha = img_bgra[:, :, 3:4].astype(np.float32) / 255.0
        premult = img_bgra[:, :, :3].astype(np.float32) * alpha
        interp = cv2.INTER_AREA if size < img_bgra.shape[0] else cv2.INTER_CUBIC
        rgb_small = cv2.resize(premult, (size, size), interpolation=interp)
        a_small = cv2.resize(alpha[:, :, 0], (size, size), interpolation=interp)
        safe_a = np.where(a_small > 1e-4, a_small, 1.0)[:, :, None]
        unpremult = np.clip(rgb_small / safe_a, 0.0, 255.0).astype(np.uint8)
        a_u8 = np.clip(np.round(a_small * 255.0), 0, 255).astype(np.uint8)
        return np.dstack([unpremult, a_u8])
    interp = cv2.INTER_AREA if size < img_bgra.shape[0] else cv2.INTER_CUBIC
    return cv2.resize(img_bgra, (size, size), interpolation=interp)


def load_smooth_tk_image(path: Path, size: int, tk_mod):
    """Load and smoothly downscale a transparent PNG into a Tkinter PhotoImage."""
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if img is not None:
        resized = resize_rgba_premultiplied(img, size)
        ok, buf = cv2.imencode(".png", resized)
        if ok:
            b64 = base64.b64encode(buf.tobytes()).decode("ascii")
            return tk_mod.PhotoImage(data=b64)
    raw = tk_mod.PhotoImage(file=str(path))
    factor = max(1, raw.width() // max(1, size))
    return raw.subsample(factor, factor) if factor > 1 else raw


def load_avatar_sprites(tk_mod, *, size: int = 128) -> dict[str, object]:
    """Load all available 2D Anime Rook VTuber sprites cleanly at `size`x`size`."""
    sprites: dict[str, object] = {}
    for key, filename in AVATAR_SPRITE_FILES.items():
        sprite_path = AVATAR_ASSETS_DIR / filename
        if sprite_path.is_file():
            try:
                sprites[key] = load_smooth_tk_image(sprite_path, size, tk_mod)
            except Exception:
                pass
    return sprites
