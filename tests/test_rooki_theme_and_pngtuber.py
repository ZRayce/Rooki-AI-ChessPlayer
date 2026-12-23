"""Tests for Rooki's 16-sprite PNGTuber pack, unified spring animations, and signature theme."""
from __future__ import annotations

import unittest

import chess
import cv2
import numpy as np

from rooki.avatar_assets import (
    ALLOWED_AVATAR_FILES,
    AVATAR_ASSETS_DIR,
    AVATAR_SPRITE_FILES,
    sprite_key_for_emotion,
)
from rooki.avatar_director import VALID_EXPRESSIONS
from rooki.floating_controls import FloatingControls
from rooki.practice_board import THEMES as BOARD_THEMES, render_practice_board_image
from rooki.stream_overlay import AVATAR_ONLY_HTML, OVERLAY_HTML, OverlayState
from rooki.theme import BUTTON_VARIANTS, RookiPalette


class RookiThemeAndPngtuberTests(unittest.TestCase):
    def test_all_16_sprites_exist_and_have_clean_rgba(self) -> None:
        self.assertEqual(len(AVATAR_SPRITE_FILES), 16)
        for key, filename in AVATAR_SPRITE_FILES.items():
            self.assertIn(filename, ALLOWED_AVATAR_FILES)
            path = AVATAR_ASSETS_DIR / filename
            self.assertTrue(path.is_file(), f"Missing sprite for {key}: {path}")
            img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
            self.assertIsNotNone(img, f"Failed to decode {path}")
            self.assertEqual(img.shape, (512, 512, 4), f"Unexpected shape for {filename}: {img.shape}")
            alpha = img[:, :, 3]
            self.assertEqual(int(alpha.min()), 0, f"{filename} should have transparent background")
            self.assertEqual(int(alpha.max()), 255, f"{filename} should have opaque foreground")
            fringe = (
                (alpha >= 10)
                & (alpha <= 200)
                & (img[:, :, 0] >= 242)
                & (img[:, :, 1] >= 242)
                & (img[:, :, 2] >= 242)
            )
            self.assertEqual(int(np.count_nonzero(fringe)), 0, f"White fringe detected in {filename}")

    def test_sprite_key_mapping_for_new_frames(self) -> None:
        self.assertEqual(sprite_key_for_emotion("wink"), "wink")
        self.assertEqual(sprite_key_for_emotion("idle", winking=True), "wink")
        self.assertEqual(sprite_key_for_emotion("idle", winking=True, blinking=True), "blink")
        self.assertEqual(sprite_key_for_emotion("smug", speaking=True, mouth="half_open"), "smug_half")
        self.assertEqual(sprite_key_for_emotion("smug", speaking=True, mouth="wide_open"), "smug_talk")
        self.assertEqual(sprite_key_for_emotion("smug", speaking=False, mouth="closed"), "smug")
        self.assertEqual(sprite_key_for_emotion("idle", profile="evil"), "evil")
        self.assertEqual(
            sprite_key_for_emotion("idle", speaking=True, mouth="half_open", profile="evil"),
            "evil_half",
        )
        self.assertEqual(
            sprite_key_for_emotion("idle", speaking=True, mouth="wide_open", profile="evil"),
            "evil_talk",
        )
        self.assertEqual(
            sprite_key_for_emotion("excited", speaking=True, mouth="wide_open", profile="evil"),
            "evil_talk",
        )
        self.assertEqual(
            sprite_key_for_emotion("idle", blinking=True, profile="evil"),
            "blink",
        )

    def test_overlay_and_avatar_html_remove_double_css_animations(self) -> None:
        forbidden = (
            "animation:talkBounce",
            "animation:happyPop",
            "animation:shockShake",
            "animation:shySway",
            "animation:sigh",
        )
        for name, html in (("OVERLAY_HTML", OVERLAY_HTML), ("AVATAR_ONLY_HTML", AVATAR_ONLY_HTML)):
            for snippet in forbidden:
                self.assertNotIn(snippet, html, f"Conflicting CSS transform left in {name}: {snippet}")
            for marker in (
                "rookiHalo",
                "fitHiDpiCanvas",
                "rooki_evil.png",
                "rooki_evil_half.png",
                "rooki_evil_talk.png",
                "rooki_wink.png",
                "rooki_smug_half.png",
                "rooki_smug_talk.png",
                "localHeadpatUntil",
                "profile-evil",
            ):
                self.assertIn(marker, html, f"Missing marker {marker} in {name}")

        self.assertIn("wink", VALID_EXPRESSIONS)
        self.assertIn("evil", VALID_EXPRESSIONS)
        self.assertIn("wink", OverlayState.VALID_MOODS)
        self.assertIn("wink", OverlayState.VALID_EMOTIONS)

    def test_rooki_theme_tokens_and_plum_board(self) -> None:
        self.assertTrue(RookiPalette.BG_DARK.startswith("#"))
        self.assertTrue(RookiPalette.LAVENDER.startswith("#"))
        self.assertTrue(RookiPalette.GOLD.startswith("#"))
        for variant in ("primary", "success", "gold", "sky", "evil", "danger", "secondary", "ghost", "pat"):
            self.assertIn(variant, BUTTON_VARIANTS)
            self.assertEqual(len(BUTTON_VARIANTS[variant]), 3)
        self.assertIn("rooki_plum", BOARD_THEMES)
        frame, region = render_practice_board_image(chess.Board(), size=320, theme_name="rooki_plum")
        self.assertEqual(frame.shape, (320, 320, 3))
        self.assertEqual(region.width, 320)

    def test_floating_controls_supports_rms_and_profile(self) -> None:
        fc = FloatingControls()
        fc.set_live_data(lip_rms="0.42", profile="evil")
        self.assertEqual(fc._live["lip_rms"], "0.42")
        self.assertEqual(fc._live["profile"], "evil")


if __name__ == "__main__":
    unittest.main()
