import tempfile
from pathlib import Path
import unittest

import chess

from rooki.core.event_bus import EventBus, EventKind
from rooki.core.state_machine import AppState, OperatingMode, RookiStateMachine
from rooki.safety.action_guard import ActionGuard, ActionPreconditions
from rooki.safety.emergency_stop import EmergencyStopController
from rooki.settings import RookiSettings, write_env_updates
from rooki.vision import _match_window_title, _parse_mic_device


class CoreEventBusTests(unittest.TestCase):
    def test_pubsub_isolation_and_secret_redaction(self):
        bus = EventBus(history_limit=20)
        received = []

        def broken_handler(_ev):
            raise RuntimeError("boom")

        bus.subscribe(EventKind.WINDOW_SELECTED, broken_handler)
        unsub = bus.subscribe(EventKind.WINDOW_SELECTED, lambda ev: received.append(ev))
        bus.emit(
            EventKind.WINDOW_SELECTED,
            "test",
            {
                "window": "Practice Board",
                "token": "top-secret-123",
                "header": "Bearer supersecretvalue",
            },
        )
        self.assertEqual(len(received), 1)
        self.assertEqual(len(bus.handler_errors), 1)
        exported = bus.export_safe_history()
        self.assertEqual(exported[0]["payload"]["token"], "[REDACTED]")
        self.assertNotIn("supersecretvalue", exported[0]["payload"]["header"])
        unsub()
        bus.emit(EventKind.WINDOW_SELECTED, "test", {"window": "Again"})
        self.assertEqual(len(received), 1)


class StateMachineAndSafetyTests(unittest.TestCase):
    def test_mode_boundaries_and_emergency_stop_latch(self):
        bus = EventBus()
        sm = RookiStateMachine(mode=OperatingMode.OBSERVE, event_bus=bus)
        self.assertFalse(sm.snapshot().automation_allowed)
        self.assertFalse(sm.snapshot().assisted_allowed)

        sm.set_mode(OperatingMode.ASSISTED_PLAY)
        self.assertFalse(sm.snapshot().automation_allowed)
        self.assertTrue(sm.snapshot().assisted_allowed)

        sm.set_mode(OperatingMode.PRACTICE_AUTOMATION)
        self.assertTrue(sm.snapshot().automation_allowed)

        sm.emergency_stop("operator button")
        self.assertEqual(sm.state, AppState.EMERGENCY_STOPPED)
        with self.assertRaises(RuntimeError):
            sm.transition(AppState.VERIFIED)
        sm.reset_emergency_stop()
        self.assertEqual(sm.state, AppState.PAUSED)

    def test_readiness_explains_disabled_start_reasons(self):
        sm = RookiStateMachine(mode=OperatingMode.PRACTICE_AUTOMATION)
        ok, reason = sm.readiness_explanation(
            window_selected=True,
            board_located=False,
            calibration_loaded=True,
            position_verified=False,
            desynchronized=False,
            game_started=False,
        )
        self.assertFalse(ok)
        self.assertIn("8x8", reason)

        ok2, reason2 = sm.readiness_explanation(
            window_selected=True,
            board_located=True,
            calibration_loaded=True,
            position_verified=True,
            desynchronized=False,
            game_started=False,
        )
        self.assertTrue(ok2)
        self.assertIn("ready", reason2.lower())

    def test_emergency_stop_controller_notifies_listeners(self):
        estop = EmergencyStopController()
        events = []
        estop.add_listener(lambda reason, src: events.append((reason, src)))
        self.assertFalse(estop.is_triggered)
        estop.trigger("hotkey pressed", source="hotkey")
        self.assertTrue(estop.is_triggered)
        self.assertEqual(events, [("hotkey pressed", "hotkey")])
        estop.reset()
        self.assertFalse(estop.is_triggered)

    def test_action_guard_enforces_every_precondition(self):
        board = chess.Board()
        base = dict(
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
            board=board,
            move_uci="e2e4",
            player_color=chess.WHITE,
            expected_position_pending=False,
        )
        self.assertTrue(ActionGuard.check_move_action(ActionPreconditions(**base)).allowed)

        for field_name, bad_value in (
            ("emergency_stopped", True),
            ("paused", True),
            ("mode", OperatingMode.OBSERVE),
            ("window_valid", False),
            ("capture_fresh", False),
            ("board_geometry_valid", False),
            ("position_verified", False),
            ("desynchronized", True),
            ("permitted_environment", False),
            ("move_uci", "e2e5"),
            ("player_color", chess.BLACK),
            ("expected_position_pending", True),
        ):
            mutated = dict(base)
            mutated[field_name] = bad_value
            decision = ActionGuard.check_move_action(ActionPreconditions(**mutated))
            self.assertFalse(decision.allowed, f"Expected refusal for {field_name}={bad_value}")

        assisted_unapproved = dict(base, mode=OperatingMode.ASSISTED_PLAY, move_approved=False)
        self.assertFalse(ActionGuard.check_move_action(ActionPreconditions(**assisted_unapproved)).allowed)
        assisted_approved = dict(base, mode=OperatingMode.ASSISTED_PLAY, move_approved=True)
        self.assertTrue(ActionGuard.check_move_action(ActionPreconditions(**assisted_approved)).allowed)

    def test_settings_round_trip_and_env_update(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg = Path(folder) / "settings.json"
            s = RookiSettings(playing_style="competitive", obs_overlay_port=9001)
            s.save(cfg)
            loaded = RookiSettings.load(cfg)
            self.assertEqual(loaded.playing_style, "competitive")
            self.assertEqual(loaded.obs_overlay_port, 9001)

            env_file = Path(folder) / ".env"
            env_file.write_text("KEEP_ME=hello\nSTOCKFISH_PATH=\n", encoding="utf-8")
            write_env_updates({"STOCKFISH_PATH": "sf.exe", "NEW_KEY": "42"}, env_file)
            text = env_file.read_text(encoding="utf-8")
            self.assertIn("KEEP_ME=hello", text)
            self.assertIn("STOCKFISH_PATH=sf.exe", text)
            self.assertIn("NEW_KEY=42", text)

    def test_vision_window_matching_and_mic_device_parsing(self):
        windows = [
            (101, "Play with the computer • lichess.org - Brave"),
            (102, "Notepad"),
        ]
        # Stale browser tab title should still match the active Brave window via app suffix!
        matched = _match_window_title(windows, "Activity • lichess.org - Brave")
        self.assertEqual(matched, (101, "Play with the computer • lichess.org - Brave"))
        self.assertEqual(_match_window_title(windows, "Brave"), (101, "Play with the computer • lichess.org - Brave"))
        self.assertIsNone(_match_window_title(windows, "Firefox"))

        self.assertEqual(_parse_mic_device("16: Microphone 1 (Realtek HD Audio)"), 16)
        self.assertEqual(_parse_mic_device("4"), 4)
        self.assertIsNone(_parse_mic_device("(System Default)"))
        self.assertIsNone(_parse_mic_device(""))


if __name__ == "__main__":
    unittest.main()
