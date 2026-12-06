import unittest

from rooki.twitch_chat import TwitchChatClient, parse_chat_command


class TwitchChatTests(unittest.TestCase):
    def make_client(self, **kwargs):
        return TwitchChatClient("client", "token", "streamer", **kwargs)

    def test_parse_supported_commands(self):
        self.assertEqual(parse_chat_command("!rooki status"), "status")
        self.assertEqual(parse_chat_command("!ROOKI pause"), "pause")
        self.assertEqual(parse_chat_command("!rooki resume"), "resume")
        self.assertIsNone(parse_chat_command("hello chat"))
        self.assertIsNone(parse_chat_command("!rooki delete"))

    def test_viewers_can_see_status_but_not_pause(self):
        client = self.make_client(get_status=lambda: "playing")
        event = {
            "chatter_user_id": "viewer",
            "badges": [],
            "message": {"text": "!rooki status"},
        }
        self.assertIn("playing", client._handle_event(event))
        event["message"]["text"] = "!rooki pause"
        self.assertIn("Only the broadcaster", client._handle_event(event))

    def test_moderators_can_pause_and_resume(self):
        actions = []
        client = self.make_client(
            on_pause=lambda: actions.append("pause"),
            on_resume=lambda: actions.append("resume"),
        )
        event = {
            "chatter_user_id": "mod-user",
            "badges": [{"set_id": "moderator", "id": "1"}],
            "message": {"text": "!rooki pause"},
        }
        self.assertIn("pausing", client._handle_event(event))
        event["message"]["text"] = "!rooki resume"
        self.assertIn("back", client._handle_event(event))
        self.assertEqual(actions, ["pause", "resume"])


if __name__ == "__main__":
    unittest.main()
