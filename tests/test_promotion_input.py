import unittest

import chess

from rooki.mouse_control import promotion_key_for_move


class PromotionInputTests(unittest.TestCase):
    def test_promotion_moves_map_to_standard_keyboard_choices(self):
        expected = {
            chess.QUEEN: "q",
            chess.ROOK: "r",
            chess.BISHOP: "b",
            chess.KNIGHT: "n",
        }
        for piece_type, key in expected.items():
            with self.subTest(piece=piece_type):
                move = chess.Move.from_uci(f"a7a8{key}")
                self.assertEqual(promotion_key_for_move(move), key)

    def test_nonpromotion_move_has_no_promotion_key(self):
        self.assertIsNone(promotion_key_for_move(chess.Move.from_uci("e2e4")))


if __name__ == "__main__":
    unittest.main()
