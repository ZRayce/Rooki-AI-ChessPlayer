import unittest
from types import SimpleNamespace

from rooki.voice import choose_streamer_voice, parse_command


class VoiceCommandTests(unittest.TestCase):
    def test_wake_phrase_command_sets_rooki_color(self):
        command = parse_command("Hey Rooki, you're black")
        self.assertEqual(command.name, "set_color")
        self.assertEqual(command.value, "black")

    def test_human_color_is_inverted_for_rooki(self):
        command = parse_command("I'm white")
        self.assertEqual(command.name, "set_color")
        self.assertEqual(command.value, "black")

    def test_pause_resume_status_and_help(self):
        self.assertEqual(parse_command("pause").name, "pause")
        self.assertEqual(parse_command("go ahead").name, "resume")
        self.assertEqual(parse_command("what is happening").name, "status")
        self.assertEqual(parse_command("help").name, "help")

    def test_unrecognized_speech_is_ignored(self):
        self.assertIsNone(parse_command("I think that was a funny move"))

    def test_negated_commands_are_ignored(self):
        self.assertIsNone(parse_command("don't pause"))
        self.assertIsNone(parse_command("do not resume"))

    def test_conflicting_commands_are_ignored(self):
        self.assertIsNone(parse_command("pause and then resume"))


class LocalVoiceSelectionTests(unittest.TestCase):
    def test_prefers_feminine_windows_voice(self):
        default = SimpleNamespace(id="default", name="Microsoft David Desktop")
        feminine = SimpleNamespace(id="zira", name="Microsoft Zira Desktop")
        self.assertIs(choose_streamer_voice([default, feminine]), feminine)

    def test_explicit_voice_preference_wins(self):
        zira = SimpleNamespace(id="zira", name="Microsoft Zira Desktop")
        jenny = SimpleNamespace(id="jenny", name="Microsoft Jenny Online")
        self.assertIs(choose_streamer_voice([zira, jenny], "jenny"), jenny)

    def test_falls_back_to_first_installed_voice(self):
        default = SimpleNamespace(id="default", name="System Voice")
        self.assertIs(choose_streamer_voice([default]), default)
        self.assertIsNone(choose_streamer_voice([]))


if __name__ == "__main__":
    unittest.main()
