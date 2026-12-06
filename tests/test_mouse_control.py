import unittest
from unittest.mock import Mock

import chess

from rooki.mouse_control import WindowMouseController


class MouseControlTests(unittest.TestCase):
    def test_refuses_illegal_move_before_mouse_action(self):
        gui = Mock()
        controller = object.__new__(WindowMouseController)
        controller.gui = gui
        board = chess.Board()
        with self.assertRaisesRegex(ValueError, "illegal"):
            controller.execute_uci(board, "e2e5", None)
        gui.moveTo.assert_not_called()

    def test_rejects_invalid_uci(self):
        controller = object.__new__(WindowMouseController)
        with self.assertRaises(ValueError):
            controller.execute_uci(chess.Board(), "not-a-move", None)


if __name__ == "__main__":
    unittest.main()
