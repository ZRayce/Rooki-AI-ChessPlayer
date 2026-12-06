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
