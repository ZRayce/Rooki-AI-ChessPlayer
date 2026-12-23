"""Tests for hardware-aware Potato/Balanced/Studio performance presets and UI optimizations."""
from __future__ import annotations

import unittest

from rooki.performance import (
    HardwareInfo,
    apply_performance_preset,
    detect_hardware,
    recommend_performance_preset,
)
from rooki.settings import RookiSettings
from rooki.stream_overlay import AVATAR_ONLY_HTML, OVERLAY_HTML, OverlayState


class PotatoPerformanceTests(unittest.TestCase):
    def test_recommend_preset_matches_hardware_tier(self) -> None:
        # Low-end laptop: 2 cores / 4 GB RAM -> potato
        p1 = recommend_performance_preset(HardwareInfo(cpu_cores=2, ram_gb=4.0, platform="win32"))
        self.assertEqual(p1.name, "potato")

        # 8 cores but only 8 GB RAM -> potato
        p2 = recommend_performance_preset(HardwareInfo(cpu_cores=8, ram_gb=8.0, platform="win32"))
        self.assertEqual(p2.name, "potato")

        # Mid-range laptop: 8 cores / 16 GB RAM -> balanced
        p3 = recommend_performance_preset(HardwareInfo(cpu_cores=8, ram_gb=16.0, platform="win32"))
        self.assertEqual(p3.name, "balanced")

        # High-spec streaming rig: 16 cores / 32 GB RAM -> studio
        p4 = recommend_performance_preset(HardwareInfo(cpu_cores=16, ram_gb=32.0, platform="win32"))
        self.assertEqual(p4.name, "studio")

    def test_apply_potato_preset_tunes_engine_vision_obs_and_board(self) -> None:
        s = RookiSettings()
        hw = HardwareInfo(cpu_cores=4, ram_gb=8.0, platform="win32")
        applied = apply_performance_preset(s, "potato", hw=hw)
        self.assertEqual(applied.name, "potato")
        self.assertTrue(s.potato_mode)
        self.assertTrue(s.low_effects_mode)
        self.assertEqual(s.stockfish_threads, 1)
        self.assertEqual(s.stockfish_hash_mb, 16)
        self.assertEqual(s.vision_fps, 6)
        self.assertEqual(s.overlay_target_fps, 24)
        self.assertEqual(s.board_supersample, 1)
        self.assertLessEqual(s.max_particles, 20)
        self.assertTrue(s.hide_preview)

    def test_detect_hardware_returns_valid_values(self) -> None:
        hw = detect_hardware()
        self.assertGreaterEqual(hw.cpu_cores, 1)
        self.assertIn("CPU", hw.summary)

    def test_overlay_state_and_html_support_potato_blur_free_fps_cap(self) -> None:
        ov = OverlayState()
        ov.update(potato_mode=True, overlay_target_fps=24)
        snap = ov.snapshot()
        self.assertTrue(snap["potato_mode"])
        self.assertEqual(snap["overlay_target_fps"], 24)

        self.assertIn("body.potato .panel", OVERLAY_HTML)
        self.assertIn("backdrop-filter:none", OVERLAY_HTML)
        self.assertIn("urlPotato", OVERLAY_HTML)
        self.assertIn("body.potato .rooki-rig img", AVATAR_ONLY_HTML)

    def test_settings_validation_clamps_performance_fields(self) -> None:
        s = RookiSettings(
            performance_preset="hyperdrive",
            vision_fps=120,
            overlay_target_fps=5,
            board_supersample=9,
        )
        issues = s.validate()
        self.assertGreaterEqual(len(issues), 4)
        self.assertEqual(s.performance_preset, "balanced")
        self.assertEqual(s.vision_fps, 30)
        self.assertEqual(s.overlay_target_fps, 12)
        self.assertEqual(s.board_supersample, 3)


if __name__ == "__main__":
    unittest.main()
