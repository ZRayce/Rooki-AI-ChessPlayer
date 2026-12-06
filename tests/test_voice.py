import unittest

from rooki.voice import parse_command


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


if __name__ == "__main__":
    unittest.main()
