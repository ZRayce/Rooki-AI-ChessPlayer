import tempfile
import unittest
from pathlib import Path

import chess

from rooki.recovery import ReconnectBackoff, SessionCheckpoint, SessionWatchdog


class SessionRecoveryTests(unittest.TestCase):
    def test_checkpoint_round_trip_preserves_full_legal_history(self):
        board = chess.Board()
        board.push_uci("e2e4")
        board.push_uci("e7e5")
        board.push_uci("g1f3")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "session.json"
            SessionCheckpoint.save(path, board, {"mode": "practice"})
            restored = SessionCheckpoint.load(path)
        self.assertEqual(restored.board.fen(), board.fen())
        self.assertEqual([m.uci() for m in restored.board.move_stack],
                         [m.uci() for m in board.move_stack])
        self.assertEqual(restored.metadata["mode"], "practice")

    def test_checkpoint_rejects_tampered_history(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "session.json"
            SessionCheckpoint.save(path, chess.Board())
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["moves"] = ["e2e5"]
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(ValueError):
                SessionCheckpoint.load(path)

    def test_checkpoint_rejects_non_object_json(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "session.json"
            path.write_text("[]", encoding="utf-8")
            with self.assertRaises(ValueError):
                SessionCheckpoint.load(path)

    def test_checkpoint_rejects_invalid_board_on_save(self):
        board = chess.Board(None)
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                SessionCheckpoint.save(Path(folder) / "session.json", board)

    def test_reconnect_backoff_grows_caps_and_resets(self):
        backoff = ReconnectBackoff(initial_seconds=1, maximum_seconds=4, multiplier=2)
        self.assertEqual([backoff.next_delay() for _ in range(5)], [1, 2, 4, 4, 4])
        backoff.reset()
        self.assertEqual(backoff.next_delay(), 1)

    def test_reconnect_backoff_rejects_invalid_parameters(self):
        with self.assertRaises(ValueError):
            ReconnectBackoff(initial_seconds=5, maximum_seconds=2)

    def test_watchdog_detects_stale_frame_stream(self):
        watchdog = SessionWatchdog(timeout_seconds=5)
        self.assertTrue(watchdog.stale(now=10))
        watchdog.heartbeat(now=10)
        self.assertFalse(watchdog.stale(now=14))
        self.assertTrue(watchdog.stale(now=16))

    def test_watchdog_rejects_nonpositive_timeout(self):
        with self.assertRaises(ValueError):
            SessionWatchdog(0)


if __name__ == "__main__":
    unittest.main()
