"""Tests for Milestone 3: 2.5D AvatarDirector, spring physics, and bounded effects."""
from __future__ import annotations

import unittest

from rooki.avatar_director import AvatarDirector, AvatarState, SpringMotion
from rooki.core.event_bus import EventBus, EventKind, RookiEvent
from rooki.stream_overlay import OverlayState


class AvatarDirectorTests(unittest.TestCase):
    def test_state_clamps_numeric_ranges_and_unknown_values(self) -> None:
        raw = AvatarState(
            expression="invalid_expr",
            mouth="invalid_mouth",
            speaking=True,
            amplitude=9.5,
            motion_energy=-4.0,
            look_target="mars",
            zoom=5.0,
            active_effects=["hearts", "fake_effect", "star_burst"],
        )
        c = raw.clamped()
        self.assertEqual(c.expression, "idle")
        self.assertEqual(c.mouth, "closed")
        self.assertEqual(c.amplitude, 1.0)
        self.assertEqual(c.motion_energy, 0.0)
        self.assertEqual(c.look_target, "camera")
        self.assertEqual(c.zoom, 1.25)
        self.assertEqual(c.active_effects, ["hearts", "star_burst"])

    def test_spring_motion_clamps_extreme_dt(self) -> None:
        spring = SpringMotion(stiffness=140.0, damping=16.0, max_dt=0.05)
        # Simulate browser tab suspension returning dt=12.0s
        pos = spring.step(target=1.0, dt=12.0)
        self.assertTrue(-50.0 <= pos <= 50.0)
        # Converges smoothly over small steps
        for _ in range(120):
            pos = spring.step(target=1.0, dt=0.016)
        self.assertAlmostEqual(pos, 1.0, delta=0.05)

    def test_verified_chess_events_map_to_expressions_and_effects(self) -> None:
        overlay = OverlayState()
        director = AvatarDirector(overlay_state=overlay)

        # Unverified brilliant tactic must be ignored
        st0 = director.handle_event(
            RookiEvent(EventKind.TACTIC_DETECTED, "test", payload={"verified": False, "brilliant": True}),
            now=10.0,
        )
        self.assertNotIn("golden_sparkles", st0.active_effects)

        # Verified brilliant tactic triggers golden_sparkles
        st1 = director.handle_event(
            RookiEvent(EventKind.TACTIC_DETECTED, "test", payload={"verified": True, "brilliant": True}),
            now=10.0,
        )
        self.assertEqual(st1.expression, "excited")
        self.assertIn("golden_sparkles", st1.active_effects)

        # Verified capture triggers chess_pieces
        st2 = director.handle_event(
            RookiEvent(EventKind.PIECE_CAPTURED, "test", payload={"verified": True}),
            now=10.5,
        )
        self.assertIn("chess_pieces", st2.active_effects)

        # Check triggers surprised + accent_pulse
        st3 = director.handle_event(
            RookiEvent(EventKind.CHECK_DETECTED, "test", payload={"verified": True}),
            now=11.0,
        )
        self.assertEqual(st3.expression, "surprised")
        self.assertIn("accent_pulse", st3.active_effects)

        # Checkmate win triggers excited + checkmate_burst + zoom
        st4 = director.handle_event(
            RookiEvent(EventKind.CHECKMATE_DETECTED, "test", payload={"verified": True, "rooki_won": True}),
            now=12.0,
        )
        self.assertEqual(st4.expression, "excited")
        self.assertIn("checkmate_burst", st4.active_effects)
        self.assertGreater(st4.zoom, 1.0)
        self.assertIn("checkmate_burst", overlay.snapshot()["active_effects"])

        # After TTL expires, effects and zoom clean up automatically
        st5 = director.state(now=20.0)
        self.assertEqual(st5.active_effects, [])
        self.assertEqual(st5.zoom, 1.0)

    def test_headpat_puzzle_creator_interrupt_and_emergency_stop(self) -> None:
        director = AvatarDirector()
        hp = director.trigger_headpat(now=1.0)
        self.assertEqual(hp.expression, "blush")
        self.assertIn("hearts", hp.active_effects)

        pz = director.handle_event(RookiEvent(EventKind.PUZZLE_COMPLETED, "test"), now=1.5)
        self.assertEqual(pz.expression, "excited")
        self.assertIn("star_burst", pz.active_effects)

        # Creator interruption clears low-priority effects and faces creator
        ci = director.handle_event(RookiEvent(EventKind.CREATOR_SPEECH_STARTED, "test"), now=2.0)
        self.assertEqual(ci.look_target, "creator")
        self.assertNotIn("hearts", ci.active_effects)
        self.assertNotIn("star_burst", ci.active_effects)

        # Emergency stop clears all effects & closes mouth
        director.handle_event(
            RookiEvent(EventKind.TTS_AUDIO_FRAME, "test", payload={"speaking": True, "mouth": "wide_open", "rms": 0.6}),
            now=2.1,
        )
        es = director.handle_event(RookiEvent(EventKind.EMERGENCY_STOP_REQUESTED, "test"), now=2.2)
        self.assertFalse(es.speaking)
        self.assertEqual(es.mouth, "closed")
        self.assertEqual(es.active_effects, [])

    def test_reduced_motion_and_low_effects_modes(self) -> None:
        overlay = OverlayState()
        director = AvatarDirector(overlay_state=overlay, low_effects=True, reduced_motion=True)
        st = director.handle_event(
            RookiEvent(EventKind.CHECKMATE_DETECTED, "test", payload={"verified": True, "rooki_won": True}),
            now=5.0,
        )
        self.assertEqual(st.zoom, 1.0)
        self.assertNotIn("checkmate_burst", st.active_effects)
        snap = overlay.snapshot()
        self.assertTrue(snap["low_effects"])
        self.assertTrue(snap["reduced_motion"])

    def test_event_bus_integration(self) -> None:
        bus = EventBus()
        overlay = OverlayState()
        director = AvatarDirector(overlay_state=overlay)
        director.attach(bus)
        try:
            bus.publish(
                RookiEvent(
                    EventKind.PERSONALITY_MODE_CHANGED,
                    "test",
                    payload={"profile": "evil", "aura": "crimson_violet"},
                )
            )
            snap = overlay.snapshot()
            self.assertEqual(snap["profile"], "evil")
            self.assertEqual(snap["aura"], "crimson_violet")
            self.assertIn("evil_aura", snap["active_effects"])
        finally:
            director.detach()


if __name__ == "__main__":
    unittest.main()
