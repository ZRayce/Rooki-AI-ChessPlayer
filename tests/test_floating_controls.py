from rooki.floating_controls import FloatingControls


def test_commands_are_queued_and_drained_in_order():
    controls = FloatingControls()
    controls._commands.put("pause")
    controls._commands.put("toggle_preview")
    controls._commands.put("stop")

    assert controls.drain_commands() == ["pause", "toggle_preview", "stop"]
    assert controls.drain_commands() == []


def test_status_is_safe_to_update_without_running_tk():
    controls = FloatingControls()
    controls.set_status("Board detected")
    assert controls._status == "Board detected"


def test_start_position_bootstrap_creates_complete_reusable_profile(tmp_path):
    import chess
    import cv2
    import numpy as np

    from rooki.piece_recognition import (
        PieceRecognizer,
        create_start_position_profile,
    )

    board = chess.Board()
    crops = []
    for square in chess.SQUARE_NAMES:
        piece = board.piece_at(chess.parse_square(square))
        base = 190 if (chess.square_file(chess.parse_square(square))
                       + chess.square_rank(chess.parse_square(square))) % 2 else 90
        image = np.full((48, 48, 3), (base, base, base), dtype=np.uint8)
        if piece is not None:
            shade = 245 if piece.color == chess.WHITE else 15
            cv2.circle(image, (24, 24), 15, (shade, shade, shade), -1)
            cv2.rectangle(image, (19, 8), (29, 39), (shade, shade, shade), -1)
        crops.append((square, image))
    destination = tmp_path / "piece_samples_autostart.json"

    recognizer = create_start_position_profile(crops, destination)
    recognizer.validate_complete()

    loaded = PieceRecognizer.load(destination)
    loaded.validate_complete()
    assert len(loaded.samples) == 64
    assert loaded.sample_counts["."] == 32


def test_start_position_bootstrap_rejects_missing_squares():
    import numpy as np
    import pytest

    from rooki.piece_recognition import create_start_position_profile

    with pytest.raises(ValueError, match="all 64 board squares"):
        create_start_position_profile([
            ("a1", np.zeros((48, 48, 3), dtype=np.uint8))
        ])


def test_live_data_updates_are_thread_safe_and_ignore_unknown_fields():
    controls = FloatingControls()
    controls.set_live_data(board="Verified", detected="Nf3", voice="Listening")
    controls.set_live_data(not_a_field="ignored")
    assert controls._live["board"] == "Verified"
    assert controls._live["detected"] == "Nf3"
    assert controls._live["voice"] == "Listening"
    assert "not_a_field" not in controls._live
