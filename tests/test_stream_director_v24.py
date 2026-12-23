"""Tests for Milestone 7: Zero-dead-air StreamDirector and speech preemption coordination."""
from __future__ import annotations

import unittest

from rooki.commentary_scheduler import CommentaryPriority, CommentaryScheduler, EmotionState
from rooki.core.event_bus import EventBus, EventKind
from rooki.stream_director import StreamDirector
from rooki.voice import NullTTSProvider


class StreamDirectorTests(unittest.TestCase):
    def _make_director(self, **kwargs) -> tuple[StreamDirector, CommentaryScheduler, EventBus]:
        sched = CommentaryScheduler(min_ambient_interval=0.0)
        bus = EventBus()
        director = StreamDirector(
            minimum_idle_seconds=25.0,
            ambient_cooldown_seconds=60.0,
            max_ambient_lines_per_10_minutes=4,
            scheduler=sched,
            event_bus=bus,
            **kwargs,
        )
        director.mark_rooki_spoke(now=100.0)
        director.mark_creator_spoke(now=100.0)
        return director, sched, bus

    def test_creator_speaking_quiet_mode_tts_busy_and_emergency_stop_suppress_output(self) -> None:
        director, sched, _bus = self._make_director()

        # Below idle threshold (only 10s elapsed)
        d0 = director.evaluate(now=110.0)
        self.assertEqual(d0.action, "silence")
        self.assertEqual(d0.reason, "below_idle_threshold")

        # Creator speaking blocks ambient speech even past idle threshold
        director.update_state(creator_speaking=True, now=100.0)
        d1 = director.evaluate(now=140.0)
        self.assertEqual(d1.action, "silence")
        self.assertEqual(d1.reason, "creator_speaking")
        director.update_state(creator_speaking=False, now=100.0)

        # Quiet mode blocks ambient speech
        director.update_state(quiet_mode=True)
        d2 = director.evaluate(now=140.0)
        self.assertEqual(d2.action, "silence")
        self.assertEqual(d2.reason, "quiet_mode")
        director.update_state(quiet_mode=False)

        # TTS busy blocks ambient speech
        director.update_state(tts_busy=True, now=100.0)
        d3 = director.evaluate(now=140.0)
        self.assertEqual(d3.action, "silence")
        self.assertEqual(d3.reason, "tts_busy")
        director.update_state(tts_busy=False)

        # Active move execution blocks ambient speech
        director.update_state(move_pending=True)
        d4 = director.evaluate(now=140.0)
        self.assertEqual(d4.action, "silence")
        self.assertEqual(d4.reason, "move_pending")
        director.update_state(move_pending=False)

        # Emergency Stop blocks all ambient output
        director.update_state(emergency_stopped=True)
        d5 = director.evaluate(now=140.0)
        self.assertEqual(d5.action, "silence")
        self.assertEqual(d5.reason, "emergency_stop")
        self.assertEqual(sched.pending_count, 0)

    def test_uncertain_board_blocks_factual_chess_claims(self) -> None:
        director, _sched, _bus = self._make_director()
        director.update_state(
            game_uncertain=True,
            verified_position_summary="White is up a rook on d8",
            active_poll=True,
        )
        d = director.evaluate(now=140.0)
        self.assertNotIn(d.action, {"chess_observation", "position_recap"})
        self.assertNotIn("rook on d8", d.text)

    def test_cooldown_rate_cap_and_no_back_to_back_category_repeat(self) -> None:
        director, sched, bus = self._make_director()
        events = []
        bus.subscribe(EventKind.STREAM_AMBIENT_PROMPT_REQUESTED, events.append)
        director.update_state(verified_position_summary="Balanced middlegame tension on the d-file")

        # First ambient fires at t=130
        d1 = director.evaluate(now=130.0)
        self.assertEqual(d1.action, "chess_observation")
        self.assertTrue(d1.submitted)

        # Within 60s cooldown -> suppressed
        director.mark_rooki_spoke(now=100.0)  # simulate silence reset check
        d_cool = director.evaluate(now=165.0)
        self.assertEqual(d_cool.action, "silence")
        self.assertEqual(d_cool.reason, "ambient_cooldown")

        # Next eligible ambient at t=200 must NOT repeat chess_observation back-to-back!
        d2 = director.evaluate(now=200.0)
        self.assertNotEqual(d2.action, "silence")
        self.assertNotEqual(d2.action, d1.action)

        # Fire 3rd and 4th within 10-minute window -> 5th is blocked by 10-min rate cap (max=4)
        d3 = director.evaluate(now=270.0)
        d4 = director.evaluate(now=340.0)
        self.assertNotEqual(d3.action, "silence")
        self.assertNotEqual(d4.action, "silence")
        d5 = director.evaluate(now=410.0)
        self.assertEqual(d5.action, "silence")
        self.assertEqual(d5.reason, "rate_cap_10m")
        self.assertEqual(len(events), 4)
        self.assertGreaterEqual(sched.pending_count, 1)

    def test_stale_revision_discard_and_creator_speech_preemption(self) -> None:
        director, sched, _bus = self._make_director()
        speech = NullTTSProvider()
        director.update_state(
            verified_position_summary="White controls the open c-file",
            context_revision=10,
        )
        d1 = director.evaluate(now=130.0)
        self.assertTrue(d1.submitted)
        self.assertEqual(sched.pending_count, 1)

        # Board advances to revision 11 -> stale ambient commentary is immediately discarded!
        director.update_state(context_revision=11)
        self.assertEqual(sched.pending_count, 0)

        # Creator interruption preempts playing ambient speech and calls speech.interrupt()
        sched.submit("Ambient line", emotion=EmotionState.AMUSED, priority=CommentaryPriority.AMBIENT, now=200.0)
        item = sched.next_ready(is_speaking=False, now=200.0)
        self.assertIsNotNone(item)
        sched.submit("Queued ambient 2", emotion=EmotionState.AMUSED, priority=CommentaryPriority.AMBIENT, now=201.0)
        preempted = sched.preempt_for_creator(speech=speech)
        self.assertTrue(preempted)
        self.assertEqual(speech.interrupted_count, 1)
        self.assertEqual(sched.pending_count, 0)
        self.assertEqual(sched.diagnostics()["last_interruption_reason"], "creator_speech")

        # Emergency stop preempts everything and halts TTS
        sched.submit("Chat reply", emotion=EmotionState.AMUSED, priority=CommentaryPriority.CHAT, now=210.0)
        sched.preempt_for_emergency_stop(speech=speech)
        self.assertEqual(speech.interrupted_count, 2)
        self.assertEqual(sched.pending_count, 0)
        self.assertEqual(sched.diagnostics()["last_interruption_reason"], "emergency_stop")


if __name__ == "__main__":
    unittest.main()
