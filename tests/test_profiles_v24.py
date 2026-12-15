"""Tests for Milestone 4: Normal & Evil Rooki personality profiles."""
from __future__ import annotations

import unittest

import chess

from rooki.core.event_bus import EventBus, EventKind
from rooki.personality import RookiPersonality
from rooki.personality_profiles import (
    EVIL_PROFILE,
    NORMAL_PROFILE,
    ProfileManager,
    enforce_shared_safety_policy,
)
from rooki.stream_overlay import OverlayState


class _FakeSpeech:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[tuple[int, int, float]] = []

    def set_voice_profile(self, *, rate_delta_pct: int = 0, pitch_delta_hz: int = 0, pitch_delta_st: float = 0.0) -> None:
        if self.fail:
            raise RuntimeError("audio provider unavailable")
        self.calls.append((rate_delta_pct, pitch_delta_hz, pitch_delta_st))


class ProfileTests(unittest.TestCase):
    def test_toggle_propagates_to_overlay_voice_personality_and_bus(self) -> None:
        bus = EventBus()
        overlay = OverlayState()
        speech = _FakeSpeech()
        personality = RookiPersonality(seed=7)
        events = []
        bus.subscribe(EventKind.PERSONALITY_MODE_CHANGED, events.append)

        mgr = ProfileManager(
            initial_profile="normal",
            event_bus=bus,
            overlay_state=overlay,
            speech=speech,
            personality=personality,
        )
        self.assertEqual(mgr.active_name, "normal")
        self.assertEqual(overlay.snapshot()["profile"], "normal")
        self.assertEqual(speech.calls[-1], (0, 0, 0.0))

        # Toggle to Evil Rooki
        prof = mgr.toggle(now=100.0)
        self.assertEqual(prof.name, "evil")
        self.assertTrue(mgr.is_evil)
        self.assertTrue(personality.is_evil)
        self.assertEqual(overlay.snapshot()["profile"], "evil")
        self.assertEqual(overlay.snapshot()["aura"], "crimson_violet")
        self.assertEqual(overlay.snapshot()["name"], EVIL_PROFILE.display_name)
        self.assertEqual(speech.calls[-1], (EVIL_PROFILE.voice_rate_delta_pct, EVIL_PROFILE.voice_pitch_delta_hz, EVIL_PROFILE.voice_pitch_delta_st))
        self.assertEqual(events[-1].payload["profile"], "evil")

        # Commentary reflects Evil style while remaining grounded & playful
        board = chess.Board()
        evil_line = personality.own_move(board, chess.Move.from_uci("e2e4"))
        self.assertIn("e4", evil_line)
        self.assertEqual(personality.mood, "smug")

        # Toggle back to Normal
        mgr.toggle(now=105.0)
        self.assertFalse(mgr.is_evil)
        self.assertEqual(overlay.snapshot()["profile"], "normal")
        self.assertEqual(overlay.snapshot()["aura"], "none")

    def test_timed_evil_mode_automatically_returns_to_normal(self) -> None:
        overlay = OverlayState()
        mgr = ProfileManager(overlay_state=overlay)
        mgr.activate_timed_evil(duration_seconds=30.0, now=1000.0)
        self.assertTrue(mgr.is_evil)
        self.assertAlmostEqual(mgr.remaining_seconds(now=1010.0) or 0.0, 20.0, delta=0.1)
        self.assertFalse(mgr.check_expiry(now=1029.0))
        self.assertTrue(mgr.is_evil)
        self.assertTrue(mgr.check_expiry(now=1030.1))
        self.assertFalse(mgr.is_evil)
        self.assertEqual(overlay.snapshot()["profile"], "normal")

    def test_provider_failure_does_not_block_mode_switching(self) -> None:
        broken_speech = _FakeSpeech(fail=True)
        mgr = ProfileManager(speech=broken_speech)
        prof = mgr.switch("evil")
        self.assertEqual(prof.name, "evil")

    def test_emergency_stop_overrides_evil_mode(self) -> None:
        mgr = ProfileManager()
        mgr.switch("evil")
        self.assertTrue(mgr.is_evil)
        mgr.on_emergency_stop()
        self.assertFalse(mgr.is_evil)
        # Cannot re-enter Evil while emergency stop is latched
        mgr.switch("evil")
        self.assertFalse(mgr.is_evil)
        mgr.clear_emergency_stop()
        mgr.switch("evil")
        self.assertTrue(mgr.is_evil)

    def test_safety_policy_is_identical_in_normal_and_evil_modes(self) -> None:
        p_norm = RookiPersonality(seed=1, profile=NORMAL_PROFILE)
        p_evil = RookiPersonality(seed=1, profile=EVIL_PROFILE)
        unsafe = "you should go die and get doxx"
        self.assertEqual(p_norm.safe_line(unsafe), p_evil.safe_line(unsafe))
        self.assertNotIn("doxx", enforce_shared_safety_policy(unsafe).lower())


if __name__ == "__main__":
    unittest.main()
