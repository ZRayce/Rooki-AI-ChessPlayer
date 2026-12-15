import json
from pathlib import Path
import tempfile
import unittest

import chess

from rooki.commentary_scheduler import CommentaryPriority, CommentaryScheduler, EmotionState
from rooki.core.event_bus import EventBus
from rooki.core.state_machine import OperatingMode
from rooki.memory import RookiMemory
from rooki.move_executor import ExecutionStage, LocalBoardController, MoveExecutionStateMachine
from rooki.obs_integration import compute_obs_auth
from rooki.personality import RookiPersonality
from rooki.safety.action_guard import ActionPreconditions
from rooki.safety.emergency_stop import EmergencyStopController
from rooki.avatar_assets import resize_rgba_premultiplied, sprite_key_for_emotion
from rooki.practice_board import TIME_CONTROLS, compute_captured_material, format_clock
from rooki.sound_fx import build_chess_sound
from rooki.twitch_chat import ChatModerationGuard, TwitchChatClient
from rooki.voice import (
    NEURAL_GIRL_VOICES,
    NullTTSProvider,
    format_speech_text,
    list_tts_voices,
    parse_command,
    pitch_shift_pcm,
)


class MoveExecutorStateMachineTests(unittest.TestCase):
    def test_full_permitted_practice_game_verified_move_by_move(self):
        live_board = chess.Board()
        controller = LocalBoardController(live_board)
        estop = EmergencyStopController()
        bus = EventBus()
        executor = MoveExecutionStateMachine(
            controller,
            emergency_stop=estop,
            event_bus=bus,
            verify_timeout_seconds=0.5,
            poll_interval_seconds=0.01,
        )

        # Fool's mate quick game executed & independently verified every move
        for uci in ("f2f3", "e7e5", "g2g4", "d8h4"):
            pre = ActionPreconditions(
                emergency_stopped=estop.is_triggered,
                paused=False,
                mode=OperatingMode.PRACTICE_AUTOMATION,
                stream_chess_mode=OperatingMode.ASSISTED_PLAY,
                window_valid=True,
                capture_fresh=True,
                board_geometry_valid=True,
                position_verified=True,
                desynchronized=False,
                permitted_environment=True,
                move_approved=True,
                board=live_board.copy(stack=True),
                move_uci=uci,
                player_color=live_board.turn,
            )
            res = executor.execute(
                pre,
                region=None,
                observe_board_fn=lambda: live_board.copy(stack=True),
            )
            self.assertTrue(res.success)
            self.assertTrue(res.verified)
            self.assertEqual(res.stage, ExecutionStage.SUCCESS)
        self.assertTrue(live_board.is_checkmate())

    def test_verification_failure_never_reports_success(self):
        live_board = chess.Board()
        controller = LocalBoardController(live_board)
        executor = MoveExecutionStateMachine(
            controller,
            verify_timeout_seconds=0.08,
            poll_interval_seconds=0.01,
        )
        stale_board = chess.Board()  # Never reflects e2e4
        pre = ActionPreconditions(
            emergency_stopped=False,
            paused=False,
            mode=OperatingMode.PRACTICE_AUTOMATION,
            stream_chess_mode=OperatingMode.ASSISTED_PLAY,
            window_valid=True,
            capture_fresh=True,
            board_geometry_valid=True,
            position_verified=True,
            desynchronized=False,
            permitted_environment=True,
            move_approved=True,
            board=live_board.copy(stack=True),
            move_uci="e2e4",
            player_color=chess.WHITE,
        )
        res = executor.execute(pre, region=None, observe_board_fn=lambda: stale_board)
        self.assertFalse(res.success)
        self.assertFalse(res.verified)
        self.assertEqual(res.stage, ExecutionStage.FAILURE)

    def test_emergency_stop_blocks_execution_immediately(self):
        live_board = chess.Board()
        controller = LocalBoardController(live_board)
        estop = EmergencyStopController()
        estop.trigger("test stop")
        executor = MoveExecutionStateMachine(controller, emergency_stop=estop)
        pre = ActionPreconditions(
            emergency_stopped=True,
            paused=False,
            mode=OperatingMode.PRACTICE_AUTOMATION,
            stream_chess_mode=OperatingMode.ASSISTED_PLAY,
            window_valid=True,
            capture_fresh=True,
            board_geometry_valid=True,
            position_verified=True,
            desynchronized=False,
            permitted_environment=True,
            move_approved=True,
            board=live_board,
            move_uci="e2e4",
            player_color=chess.WHITE,
        )
        res = executor.execute(pre, region=None, observe_board_fn=lambda: live_board)
        self.assertFalse(res.success)
        self.assertEqual(live_board.ply(), 0)


class VoicePersonalityMemoryStageTests(unittest.TestCase):
    def test_expanded_voice_commands_and_null_tts(self):
        self.assertEqual(parse_command("emergency stop").name, "emergency_stop")
        self.assertEqual(parse_command("rescan the board").name, "rescan")
        self.assertEqual(parse_command("approve move").name, "approve_move")
        self.assertEqual(parse_command("cancel move").name, "reject_move")
        self.assertEqual(parse_command("explain move").name, "explain_move")
        self.assertEqual(parse_command("who is winning").name, "evaluation")
        self.assertEqual(parse_command("what was the last move").name, "last_move")
        self.assertEqual(parse_command("mute voice").name, "mute")
        self.assertEqual(parse_command("unmute").name, "unmute")

        tts = NullTTSProvider()
        tts.speak("Hello!", "excited", interrupt=True)
        self.assertEqual(tts.spoken, [("Hello!", "excited")])
        self.assertEqual(tts.interrupted_count, 1)

    def test_girl_voice_pitch_shift_presets_and_vtuber_sprite_mapping(self):
        import numpy as np

        sr = 22050
        t = np.linspace(0.0, 0.25, int(sr * 0.25), dtype=np.float32)
        mono = np.sin(2.0 * np.pi * 220.0 * t).astype(np.float32)
        shifted, out_sr = pitch_shift_pcm(mono, sr, 3.0)
        self.assertEqual(out_sr, sr)
        self.assertEqual(shifted.ndim, 1)
        self.assertLess(shifted.shape[0], mono.shape[0])
        self.assertLessEqual(float(np.max(np.abs(shifted))), 1.0)

        stereo = np.stack([mono, mono * 0.5], axis=1)
        shifted_st, _ = pitch_shift_pcm(stereo, sr, 2.8)
        self.assertEqual(shifted_st.ndim, 2)
        self.assertEqual(shifted_st.shape[1], 2)

        voices = list_tts_voices()
        self.assertIn(NEURAL_GIRL_VOICES[0][0], voices)
        self.assertEqual(sprite_key_for_emotion("amused", speaking=False, mouth_open=False), "idle")
        self.assertEqual(sprite_key_for_emotion("amused", speaking=False, mouth_open=False, blinking=True), "blink")
        self.assertEqual(sprite_key_for_emotion("amused", speaking=True, mouth_open=True, blinking=True), "happy")
        self.assertEqual(sprite_key_for_emotion("thinking", speaking=False, mouth_open=False), "smug")
        self.assertEqual(sprite_key_for_emotion("surprised", speaking=True, mouth_open=True, blinking=True), "surprised")
        self.assertEqual(sprite_key_for_emotion("excited"), "excited")
        self.assertEqual(sprite_key_for_emotion("victory"), "excited")
        self.assertEqual(sprite_key_for_emotion("shy"), "blush")
        self.assertEqual(sprite_key_for_emotion("blush"), "blush")
        self.assertEqual(sprite_key_for_emotion("heartbreak"), "cry")
        self.assertEqual(sprite_key_for_emotion("disappointed"), "cry")
        self.assertEqual(sprite_key_for_emotion("angry"), "angry")
        self.assertEqual(sprite_key_for_emotion("frustrated"), "angry")

        # Chess SAN speech pronunciation polish
        self.assertEqual(format_speech_text("CHECK! Nxf3+!"), "CHECK! Knight takes f3, check!")
        self.assertEqual(format_speech_text("O-O-O# wins"), "castles queenside, checkmate wins")
        self.assertEqual(format_speech_text("e8=Q+ and exd5"), "e8 promotes to Queen, check and e takes d5")
        self.assertEqual(format_speech_text("ROOKI.exe played Bb5"), "Rooki played Bishop b5")
        self.assertEqual(format_speech_text("Nice plan, chat!"), "Nice plan, chat!")

        # Procedural wooden chess SFX synthesis
        for kind in ("move", "capture", "castle", "check", "promote", "victory", "defeat", "start"):
            wf = build_chess_sound(kind)
            self.assertGreater(wf.size, 500)
            self.assertTrue(np.all(np.isfinite(wf)))
            self.assertLessEqual(float(np.max(np.abs(wf))), 1.0)

        # Premultiplied RGBA anti-aliased sprite downscale
        rgba = np.zeros((256, 256, 4), dtype=np.uint8)
        rgba[64:192, 64:192] = (200, 120, 240, 255)
        small = resize_rgba_premultiplied(rgba, 64)
        self.assertEqual(small.shape, (64, 64, 4))
        self.assertEqual(int(small[32, 32, 3]), 255)
        self.assertEqual(int(small[0, 0, 3]), 0)

        # Victory reaction vs loss + captured material tracking
        p = RookiPersonality(seed=7)
        win_line = p.game_end("mate", rooki_won=True)
        self.assertEqual(p.emotion, EmotionState.CELEBRATING)
        self.assertTrue(bool(win_line))
        p.opponent_move("Qxh2+")
        self.assertEqual(p.emotion, EmotionState.SURPRISED)
        p.opponent_move("Nxe5")
        self.assertEqual(p.emotion, EmotionState.ANGRY)
        blush_line = p.blush_reaction()
        self.assertEqual(p.emotion, EmotionState.SHY)
        self.assertTrue(bool(blush_line))
        angry_line = p.fired_up_reaction()
        self.assertEqual(p.emotion, EmotionState.ANGRY)
        self.assertTrue(bool(angry_line))

        b = chess.Board()
        for uci in ("e2e4", "d7d5", "e4d5"):
            b.push_uci(uci)
        w_cap, b_cap, diff = compute_captured_material(b)
        self.assertEqual(w_cap, "♟")
        self.assertEqual(b_cap, "")
        self.assertEqual(diff, 1)

        # Chess clock formatting & presets
        self.assertIn("3+2", TIME_CONTROLS)
        self.assertEqual(format_clock(300), "5:00")
        self.assertEqual(format_clock(65), "1:05")
        self.assertEqual(format_clock(9.4), "0:09.4")
        self.assertEqual(format_clock(-2), "0:00.0")

    def test_commentary_scheduler_priority_dedupe_and_expiry(self):
        sched = CommentaryScheduler(min_ambient_interval=2.0)
        self.assertTrue(sched.submit("Move e4!", priority=CommentaryPriority.MOVE, now=10.0))
        self.assertTrue(sched.submit("EMERGENCY!", priority=CommentaryPriority.EMERGENCY, now=10.1))
        first = sched.next_ready(is_speaking=True, now=10.2)
        self.assertIsNotNone(first)
        assert first is not None
        self.assertEqual(first.text, "EMERGENCY!")
        # Move line should wait while speaking
        self.assertIsNone(sched.next_ready(is_speaking=True, now=10.3))
        second = sched.next_ready(is_speaking=False, now=10.4)
        self.assertIsNotNone(second)
        assert second is not None
        self.assertEqual(second.text, "Move e4!")
        # Duplicate move line suppressed
        self.assertFalse(sched.submit("Move e4!", priority=CommentaryPriority.MOVE, now=10.5))
        # Expired line dropped
        sched.submit("Old line", priority=CommentaryPriority.MOVE, ttl_seconds=1.0, now=11.0)
        self.assertIsNone(sched.next_ready(is_speaking=False, now=15.0))

    def test_personality_honest_uncertainty_and_verified_qa(self):
        p = RookiPersonality(seed=1)
        unc = p.uncertain_board("blurry frame")
        self.assertIn("not completely sure", unc.lower())
        self.assertEqual(p.emotion, EmotionState.THINKING)

        ans = p.answer_question("whose turn is it?", board=chess.Board())
        self.assertIn("White", ans)
        ans_no_eval = p.answer_question("what is the eval?", eval_text=None)
        self.assertIn("don't have a verified", ans_no_eval.lower())

    def test_memory_preferences_patterns_and_export(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "mem.sqlite3"
            mem = RookiMemory(db)
            mem.set_preference("orientation", "white-bottom")
            self.assertEqual(mem.get_preference("orientation"), "white-bottom")
            self.assertEqual(mem.record_pattern("tactical_oversight", "Missed fork"), 1)
            self.assertEqual(mem.record_pattern("tactical_oversight", "Hung knight"), 2)
            self.assertIn("tactical oversight", mem.training_focus())
            gid = mem.save_game("1-0", "1. e4 e5 1-0", 2)
            self.assertEqual(len(mem.list_games()), 1)
            out = mem.export_snapshot(Path(folder) / "export.json")
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["preferences"]["orientation"], "white-bottom")
            self.assertTrue(mem.delete_game(gid))
            mem.clear_all()
            self.assertEqual(mem.stats()["games"], 0)

    def test_obs_auth_and_twitch_moderation_guard(self):
        auth = compute_obs_auth("secret", "salt123", "challenge456")
        self.assertEqual(len(auth), 44)  # base64-encoded SHA-256

        guard = ChatModerationGuard(
            user_cooldown_seconds=5.0,
            global_cooldown_seconds=1.0,
            blocked_users=["spammer"],
            blocked_terms=["badword"],
        )
        ok, _ = guard.check("u1", "viewer1", "!rooki status", now=10.0)
        self.assertTrue(ok)
        ok_rate, reason = guard.check("u1", "viewer1", "!rooki status", now=11.0)
        self.assertFalse(ok_rate)
        self.assertIn("rate limit", reason)
        ok_blk, _ = guard.check("u2", "spammer", "!rooki status", now=20.0)
        self.assertFalse(ok_blk)
        ok_word, _ = guard.check("u3", "viewer3", "badword", now=25.0)
        self.assertFalse(ok_word)

        client = TwitchChatClient(
            "cid", "tok", "mychan",
            get_eval=lambda: "+0.50 (White)",
            get_opening=lambda: "Italian Game",
            get_last_move=lambda: "Bc4",
            moderation=ChatModerationGuard(user_cooldown_seconds=0.0, global_cooldown_seconds=0.0),
        )
        client.broadcaster_id = "999"
        reply = client._handle_event({"chatter_user_id": "1", "message": {"text": "!rooki eval"}, "badges": []})
        self.assertIn("+0.50 (White)", reply or "")
        # Moderator mute silences viewers
        mod_mute = client._handle_event({"chatter_user_id": "999", "message": {"text": "!rooki mute"}, "badges": []})
        self.assertIn("muted", (mod_mute or "").lower())
        silenced = client._handle_event({"chatter_user_id": "1", "message": {"text": "!rooki status"}, "badges": []})
        self.assertIsNone(silenced)


if __name__ == "__main__":
    unittest.main()
