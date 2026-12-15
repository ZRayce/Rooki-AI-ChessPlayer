import unittest
from unittest.mock import patch

import chess

from rooki.game import play_game


class FakeMemory:
    def __init__(self):
        self.saved = []
        self.lessons = []

    def get_profile(self, key, default=1.0):
        return 1.0

    def save_game(self, result, pgn, plies):
        self.saved.append((result, pgn, plies))
        return 42

    def add_lesson(self, lesson, source_game_id=None):
        self.lessons.append((lesson, source_game_id))

    def stats(self):
        return {"games": len(self.saved), "plies": sum(x[2] for x in self.saved),
                "lessons": len(self.lessons)}


class FirstLegalMoveBrain:
    def choose_move(self, board):
        return next(iter(board.legal_moves))


class LocalGameTests(unittest.TestCase):
    def test_practice_game_uses_memory_and_emits_personality_lines(self):
        memory = FakeMemory()
        inputs = iter(["e4", "quit"])
        messages = []
        game_id = play_game(
            input_fn=lambda _prompt: next(inputs),
            output_fn=messages.append,
            memory=memory,
            brain=FirstLegalMoveBrain(),
            reviewer=lambda _pgn: ["I should check my opponent's threats."],
        )

        self.assertEqual(game_id, 42)
        self.assertEqual(len(memory.saved), 1)
        result, pgn, plies = memory.saved[0]
        self.assertEqual(result, "*")
        self.assertEqual(plies, 2)
        self.assertIn("1. e4", pgn)
        self.assertEqual(memory.lessons, [
            ("I should check my opponent's threats.", 42)
        ])
        text_messages = [message for message in messages if isinstance(message, str)]
        self.assertTrue(any(any(marker in message.lower()
                                for marker in ("chat", "board", "game", "training arc"))
                            for message in text_messages))
        self.assertTrue(any("Saved game #42" in message for message in text_messages))
        self.assertTrue(any("Notebook:" in message for message in text_messages))

    def test_default_brain_receives_persistent_memory(self):
        memory = FakeMemory()
        inputs = iter(["quit"])
        with patch("rooki.game.BeginnerBrain") as brain_factory:
            play_game(
                input_fn=lambda _prompt: next(inputs),
                output_fn=lambda _message: None,
                memory=memory,
                reviewer=lambda _pgn: [],
            )
        brain_factory.assert_called_once_with(memory=memory)

    def test_quitting_before_first_move_does_not_save_empty_game(self):
        memory = FakeMemory()
        inputs = iter(["quit"])
        result = play_game(
            input_fn=lambda _prompt: next(inputs),
            output_fn=lambda _message: None,
            memory=memory,
            brain=FirstLegalMoveBrain(),
            reviewer=lambda _pgn: [],
        )
        self.assertIsNone(result)
        self.assertEqual(memory.saved, [])


if __name__ == "__main__":
    unittest.main()
