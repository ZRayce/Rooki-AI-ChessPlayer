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

    def test_legal_move_is_dragged_between_square_centers(self):
        controller = object.__new__(WindowMouseController)
        controller.square_center = Mock(side_effect=[(10, 20), (30, 40)])
        controller.drag = Mock()
        board = chess.Board()
        move = controller.execute_uci(board, "e2e4", object(), "white-bottom")
        self.assertEqual(move.uci(), "e2e4")
        controller.drag.assert_called_once_with((10, 20), (30, 40))

    def test_rejects_invalid_uci(self):
        controller = object.__new__(WindowMouseController)
        with self.assertRaises(ValueError):
            controller.execute_uci(chess.Board(), "not-a-move", None)

    def test_frame_mapping_rejects_coordinates_outside_capture(self):
        controller = object.__new__(WindowMouseController)
        controller.frame_width = 800
        controller.frame_height = 600
        with self.assertRaisesRegex(ValueError, "outside"):
            controller.frame_to_screen(800, 200)


if __name__ == "__main__":
    unittest.main()
