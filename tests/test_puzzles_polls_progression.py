"""Unit tests for Tactical Puzzles, Chat Move Voting, XP/Achievements, Soundboard, and OBS /board."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import ProxyHandler, build_opener

import chess
import numpy as np

from rooki.chat_poll import MoveVotePoll
from rooki.memory import RookiMemory, xp_to_level
from rooki.puzzles import PUZZLE_BANK, PuzzleSession
from rooki.sound_fx import build_chess_sound
from rooki.stream_overlay import OverlayState, create_overlay_server


def _open_local(url: str, timeout: float = 2.0):
    return build_opener(ProxyHandler({})).open(url, timeout=timeout)


class TacticalPuzzleTests(unittest.TestCase):
    def test_every_curated_puzzle_is_legal_and_verified(self):
        self.assertGreaterEqual(len(PUZZLE_BANK), 16)
        for pz in PUZZLE_BANK:
            board = chess.Board(pz.fen)
            self.assertTrue(board.is_valid(), f"Invalid FEN in {pz.puzzle_id}")
            for uci in pz.solution_uci:
                mv = chess.Move.from_uci(uci)
                self.assertIn(mv, board.legal_moves, f"Illegal move {uci} in {pz.puzzle_id}")
                board.push(mv)
            if "Mate" in pz.theme or "Sacrifice" in pz.theme:
                self.assertTrue(board.is_checkmate(), f"Expected checkmate in {pz.puzzle_id}")

    def test_puzzle_session_multi_step_and_wrong_move_handling(self):
        session = PuzzleSession(seed=3)
        # Load a 2-move mate puzzle (Opera Game finish: Qb8+ Nxb8 Rd8#)
        opera_idx = next(i for i, p in enumerate(PUZZLE_BANK) if p.puzzle_id == "m2_opera_finish")
        session.load_puzzle(opera_idx)

        # Wrong legal move resets streak without mutating board
        wrong_status, reply = session.submit_move(chess.Move.from_uci("h2h3"))
        self.assertEqual(wrong_status, "wrong")
        self.assertIsNone(reply)
        self.assertEqual(session.streak, 0)
        self.assertEqual(session.step, 0)

        # Step 1: Qb8+ -> auto-plays Nxb8
        st1, opp = session.submit_move(chess.Move.from_uci("b3b8"))
        self.assertEqual(st1, "continue")
        self.assertEqual(opp, chess.Move.from_uci("d7b8"))

        # Step 2: Rd8# -> solved!
        st2, opp2 = session.submit_move(chess.Move.from_uci("d1d8"))
        self.assertEqual(st2, "solved")
        self.assertIsNone(opp2)
        self.assertTrue(session.is_solved)
        self.assertEqual(session.solved_count, 1)
        self.assertEqual(session.streak, 1)


class ChatMovePollTests(unittest.TestCase):
    def test_move_vote_poll_validates_deduplicates_and_tallies(self):
        board = chess.Board()
        poll = MoveVotePoll(duration_seconds=20.0)
        poll.start(board)

        self.assertEqual(poll.record_vote("u1", "e4", board), "e4")
        self.assertEqual(poll.record_vote("u2", "!vote nf3", board), "Nf3")
        self.assertEqual(poll.record_vote("u3", "e2e4", board), "e4")
        # Illegal move rejected
        self.assertIsNone(poll.record_vote("u4", "Qh8", board))
        self.assertIsNone(poll.record_vote("u5", "hello chat!", board))

        standings, total = poll.standings()
        self.assertEqual(total, 3)
        self.assertEqual(standings[0].san, "e4")
        self.assertEqual(standings[0].votes, 2)
        self.assertEqual(poll.winning_move(board), chess.Move.from_uci("e2e4"))

        # Voter u1 changes vote from e4 to Nf3 -> Nf3 takes the lead!
        self.assertEqual(poll.record_vote("u1", "play Nf3", board), "Nf3")
        self.assertEqual(poll.winning_move(board), chess.Move.from_uci("g1f3"))
        self.assertIn("Nf3", poll.summary_text())


class ProgressionSoundboardAndObsBoardTests(unittest.TestCase):
    def test_xp_levels_streaks_and_achievements_persist_and_reset(self):
        self.assertEqual(xp_to_level(0), (1, 0, 100))
        self.assertEqual(xp_to_level(100), (2, 0, 140))

        with tempfile.TemporaryDirectory() as folder:
            mem = RookiMemory(Path(folder) / "prog.sqlite3")
            r1 = mem.record_game_outcome(won=True)
            self.assertEqual(r1["wins"], 1)
            self.assertEqual(r1["win_streak"], 1)
            self.assertTrue(any("First Match" in b for b in r1["unlocked"]))
            self.assertTrue(any("Rooki Challenger" in b for b in r1["unlocked"]))

            # 3-game win streak unlocks Hat-Trick + triggers level up!
            mem.record_game_outcome(won=True)
            r3 = mem.record_game_outcome(won=True)
            self.assertEqual(r3["win_streak"], 3)
            self.assertTrue(any("Hat-Trick" in b for b in r3["unlocked"]))
            self.assertGreaterEqual(r3["level"], 2)

            pz = mem.record_puzzle_solved(streak=3)
            self.assertEqual(pz["puzzles_solved"], 1)
            self.assertTrue(any("Puzzle Rush" in b for b in pz["unlocked"]))

            snap_path = mem.export_snapshot(Path(folder) / "snap.json")
            snap = json.loads(snap_path.read_text(encoding="utf-8"))
            self.assertEqual(snap["progression"]["wins"], 3)
            self.assertEqual(snap["progression"]["puzzles_solved"], 1)

            mem.clear_all()
            cleared = mem.progression_summary()
            self.assertEqual(cleared["xp"], 0)
            self.assertEqual(cleared["achievements"], [])

    def test_vtuber_soundboard_waveforms_are_clean_and_bounded(self):
        for kind in ("level_up", "sparkle", "hype", "blunder_trombone", "drumroll"):
            wf = build_chess_sound(kind)
            self.assertGreater(wf.size, 1000)
            self.assertTrue(np.all(np.isfinite(wf)))
            self.assertLessEqual(float(np.max(np.abs(wf))), 1.0)

    def test_obs_board_endpoint_and_poll_state_fields(self):
        state = OverlayState()
        state.update(
            fen="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
            last_move_uci="e2e4",
            orientation="white-bottom",
            poll_text="Chat Vote (4): e5 (75%) | c5 (25%)",
            level_badge="Lv.3 🔥2",
        )
        server = create_overlay_server(state, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            with _open_local(f"http://127.0.0.1:{port}/board?theme=midnight", timeout=2) as resp:
                html = resp.read().decode("utf-8")
                self.assertIn("boardGrid", html)
                self.assertIn("Rooki Live Chessboard", html)
            with _open_local(f"http://127.0.0.1:{port}/state", timeout=2) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(payload["last_move_uci"], "e2e4")
            self.assertEqual(payload["level_badge"], "Lv.3 🔥2")
            self.assertIn("Chat Vote", payload["poll_text"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
