"""End-to-end integration tests for Rooki v2.4 Phase 1 & Phase 2."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import ProxyHandler, build_opener

import numpy as np

from rooki.avatar_director import AvatarDirector
from rooki.chat_responder import StreamChatResponder
from rooki.commentary_scheduler import CommentaryPriority, CommentaryScheduler, EmotionState
from rooki.core.event_bus import EventBus, EventKind, RookiEvent
from rooki.lipsync import LipSyncAnalyzer
from rooki.llm_commentary import CommentaryContext, CommentaryPlanner, CommentaryRequest
from rooki.memory import RookiMemory
from rooki.personality import RookiPersonality
from rooki.personality_profiles import ProfileManager
from rooki.settings import RookiSettings
from rooki.stream_chat import ChatMessage
from rooki.stream_director import StreamDirector
from rooki.stream_overlay import OverlayState, create_overlay_server
from rooki.voice import NullTTSProvider


class V24IntegrationTests(unittest.TestCase):
    def test_verified_move_and_checkmate_coordinate_avatar_overlay_and_commentary(self) -> None:
        bus = EventBus()
        overlay = OverlayState()
        director = AvatarDirector(overlay_state=overlay)
        director.attach(bus)
        planner = CommentaryPlanner(enabled=False)  # Offline deterministic mode
        sched = CommentaryScheduler(min_ambient_interval=0.0)
        try:
            bus.publish(
                RookiEvent(
                    EventKind.MOVE_VERIFIED,
                    "chess.pipeline",
                    payload={"san": "Qxf7+", "capture": True, "verified": True},
                )
            )
            self.assertIn("chess_pieces", overlay.snapshot()["active_effects"])

            bus.publish(
                RookiEvent(
                    EventKind.CHECKMATE_DETECTED,
                    "chess.pipeline",
                    payload={"verified": True, "rooki_won": True, "san": "Qh7#"},
                )
            )
            snap = overlay.snapshot()
            self.assertEqual(snap["emotion"], "excited")
            self.assertIn("checkmate_burst", snap["active_effects"])
            self.assertGreater(snap["avatar_zoom"], 1.0)

            res = planner.generate(
                CommentaryRequest(
                    category="move_reaction",
                    context=CommentaryContext(last_verified_move_san="Qh7#", check_status="checkmate"),
                    fallback_text="CHECKMATE! Qh7#!",
                )
            )
            self.assertTrue(res.used_fallback)
            self.assertTrue(
                sched.submit(res.text, emotion=EmotionState.CELEBRATING, priority=CommentaryPriority.GAME_END)
            )
            self.assertIsNotNone(sched.next_ready())
        finally:
            director.detach()

    def test_lipsync_event_bus_drives_overlay_and_resets_on_interrupt(self) -> None:
        bus = EventBus()
        overlay = OverlayState()
        director = AvatarDirector(overlay_state=overlay)
        director.attach(bus)
        analyzer = LipSyncAnalyzer()
        try:
            # Loud speech frame opens mouth
            t = np.linspace(0.0, 0.04, 640, endpoint=False)
            loud = (0.45 * np.sin(2 * np.pi * 350 * t)).astype(np.float32)
            for step in range(4):
                lip = analyzer.process_frame(loud, speaking=True, now=float(step))
                bus.publish(RookiEvent(EventKind.TTS_AUDIO_FRAME, "voice", payload=lip.to_dict()))
            self.assertEqual(overlay.snapshot()["lip_mouth"], "wide_open")
            self.assertGreater(overlay.snapshot()["lip_rms"], 0.2)

            # TTS interruption immediately closes mouth and zeros RMS
            lip_reset = analyzer.reset(now=5.0)
            bus.publish(RookiEvent(EventKind.TTS_INTERRUPTED, "voice", payload=lip_reset.to_dict()))
            self.assertEqual(overlay.snapshot()["lip_mouth"], "closed")
            self.assertEqual(overlay.snapshot()["lip_rms"], 0.0)
        finally:
            director.detach()

    def test_creator_speech_preempts_ambient_and_clears_low_priority_effects(self) -> None:
        bus = EventBus()
        overlay = OverlayState()
        avatar = AvatarDirector(overlay_state=overlay)
        avatar.attach(bus)
        sched = CommentaryScheduler(min_ambient_interval=0.0)
        speech = NullTTSProvider()
        director = StreamDirector(
            minimum_idle_seconds=20.0,
            ambient_cooldown_seconds=45.0,
            scheduler=sched,
            event_bus=bus,
        )
        director.mark_rooki_spoke(now=10.0)
        director.mark_creator_spoke(now=10.0)
        try:
            avatar.trigger_headpat(now=50.0)
            self.assertIn("hearts", overlay.snapshot()["active_effects"])
            d = director.evaluate(now=50.0)
            self.assertTrue(d.submitted)
            # Start speaking ambient item
            _item = sched.next_ready(now=50.0)
            # Creator starts talking -> preempts speech & clears low-priority avatar effects
            director.update_state(creator_speaking=True, now=51.0)
            bus.publish(RookiEvent(EventKind.CREATOR_SPEECH_STARTED, "voice"))
            self.assertTrue(sched.preempt_for_creator(speech=speech))
            self.assertEqual(speech.interrupted_count, 1)
            self.assertNotIn("hearts", overlay.snapshot()["active_effects"])
            self.assertEqual(overlay.snapshot()["look_target"], "creator")
        finally:
            avatar.detach()

    def test_obs_overlay_serves_all_routes_and_new_half_mouth_sprite(self) -> None:
        overlay = OverlayState()
        overlay.update(low_effects=True, reduced_motion=True)
        server = create_overlay_server(overlay, port=0)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        opener = build_opener(ProxyHandler({}))
        try:
            for route in ("/overlay", "/avatar", "/board", "/captions", "/state", "/assets/rooki_mouth_half.png"):
                with opener.open(f"http://127.0.0.1:{port}{route}", timeout=3) as resp:
                    self.assertEqual(resp.status, 200, f"Failed route {route}")
                    data = resp.read()
                    self.assertGreater(len(data), 16)
                    if route == "/state":
                        snap = json.loads(data.decode("utf-8"))
                        self.assertIn("lip_mouth", snap)
                        self.assertIn("profile", snap)
                        self.assertTrue(snap["low_effects"])
                        self.assertTrue(snap["reduced_motion"])
        finally:
            server.shutdown()
            server.server_close()

    def test_settings_validation_clamps_out_of_range_values(self) -> None:
        s = RookiSettings(
            rms_publish_hz=999,
            max_particles=5,
            personality_profile="invalid_mode",
            llm_timeout_seconds=0.01,
            stream_director_max_ambient_per_10m=999,
        )
        issues = s.validate()
        self.assertGreaterEqual(len(issues), 5)
        self.assertEqual(s.rms_publish_hz, 60)
        self.assertEqual(s.max_particles, 10)
        self.assertEqual(s.personality_profile, "normal")
        self.assertEqual(s.llm_timeout_seconds, 0.5)
        self.assertEqual(s.stream_director_max_ambient_per_10m, 30)

    def test_viewer_return_greeting_and_opt_out_with_evil_profile_active(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mem = RookiMemory(path=Path(td) / "test.sqlite3")
            pers = RookiPersonality(seed=3, memory=mem)
            pm = ProfileManager(personality=pers)
            pm.switch("evil")
            resp = StreamChatResponder(personality=pers, memory=mem, viewer_memory_enabled=True)
            resp.handle_message(
                ChatMessage(platform="twitch", channel="#rooki", author="Kira", author_id="k1", text="!rooki favopening French Defense"),
                now=1.0,
            )
            r2 = resp.handle_message(
                ChatMessage(platform="twitch", channel="#rooki", author="Kira", author_id="k1", text="hi rooki"),
                now=10.0,
            )
            self.assertIn("French Defense", r2.reply_text)
            resp.handle_message(
                ChatMessage(platform="twitch", channel="#rooki", author="Kira", author_id="k1", text="!rookimemory off"),
                now=20.0,
            )
            self.assertIsNone(mem.safe_viewer_greeting("twitch", "k1"))

    def test_practice_board_runtime_wires_all_v24_subsystems(self) -> None:
        import chess
        from rooki.practice_board import PracticeBoardApp

        app = PracticeBoardApp(
            settings=RookiSettings(voice_enabled=False, obs_overlay_enabled=False, sfx_enabled=False),
            solo_mode=True,
        )
        try:
            # Verify every v2.4 subsystem is instantiated & attached
            self.assertIsNotNone(app.event_bus)
            self.assertIsNotNone(app.avatar_director)
            self.assertIsNotNone(app.profile_manager)
            self.assertIsNotNone(app.stream_director)
            self.assertIsNotNone(app.commentary_planner)
            self.assertIsNotNone(app.commentary_scheduler)

            # Scholar's Mate final verified move -> checkmate_burst + zoom + stream_director revision
            b = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4")
            mv = chess.Move.from_uci("h5f7")
            after = b.copy()
            after.push(mv)
            app._publish_verified_move_events(b, mv, after, by_rooki=True)
            av = app.avatar_director.state()
            self.assertEqual(av.expression, "excited")
            self.assertIn("checkmate_burst", av.active_effects)
            self.assertGreater(av.zoom, 1.0)

            # Persona switch propagates live to personality & avatar_director
            app.profile_manager.switch("evil")
            self.assertTrue(app.personality.is_evil)
            self.assertEqual(app.avatar_director.state().profile, "evil")
            app.profile_manager.on_emergency_stop()
            self.assertFalse(app.personality.is_evil)
            self.assertEqual(app.avatar_director.state().profile, "normal")
        finally:
            app.avatar_director.detach()
            app.engine.close()


if __name__ == "__main__":
    unittest.main()
