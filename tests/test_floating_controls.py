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
    import numpy as np

    from rooki.piece_recognition import (
        PieceRecognizer,
        create_start_position_profile,
    )

    rng = np.random.default_rng(7)
    crops = [
        (square, rng.integers(0, 256, (48, 48, 3), dtype=np.uint8))
        for square in chess.SQUARE_NAMES
    ]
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
