import io
import json
import unittest

import chess

from rooki.autonomous import AutonomousPlayer
from rooki.voice import VoiceCommand
from rooki.lichess_bot import (
    LichessAPI, LichessAPIError, LichessBotAdapter,
    board_from_lichess_state, game_from_full_event,
)


class FakeResponse:
    def __init__(self, payload=b""):
        self.payload = payload
        self.closed = False

    def read(self):
        return self.payload

    def __iter__(self):
        return iter(self.payload.splitlines(keepends=True))

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()

    def close(self):
        self.closed = True


class FakeOpener:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, request, timeout=30):
        self.requests.append((request, timeout))
        return self.responses.pop(0)


class FixedBrain:
    def __init__(self, uci):
        self.uci = uci

    def choose_move(self, board):
        return chess.Move.from_uci(self.uci)


class LichessBotTests(unittest.TestCase):
    def test_board_reconstruction_from_uci_history(self):
        board = board_from_lichess_state("startpos", "e2e4 e7e5 g1f3")
        self.assertEqual(board.ply(), 3)
        self.assertEqual(board.peek().uci(), "g1f3")
        self.assertEqual(board.turn, chess.BLACK)

    def test_rejects_illegal_stream_move(self):
        with self.assertRaises(LichessAPIError):
            board_from_lichess_state("startpos", "e2e5")

    def test_identifies_bot_color_from_full_event(self):
        event = {
            "type": "gameFull", "id": "abc123", "initialFen": "startpos",
            "white": {"id": "opponent"}, "black": {"id": "rooki"},
            "state": {"moves": "e2e4", "status": "started"},
        }
        game = game_from_full_event(event, "Rooki")
        self.assertEqual(game.game_id, "abc123")
        self.assertEqual(game.player_color, chess.BLACK)
        self.assertEqual(game.board.turn, chess.BLACK)

    def test_api_auth_and_move_endpoint(self):
        response = FakeResponse(b'{"ok":true}')
        opener = FakeOpener([response])
        api = LichessAPI("secret-token", opener=opener)
        result = api.make_move("game/id", "e2e4")
        request, _timeout = opener.requests[0]
        self.assertEqual(result, {"ok": True})
        self.assertEqual(request.get_header("Authorization"), "Bearer secret-token")
        self.assertTrue(request.full_url.endswith("/api/bot/game/game%2Fid/move/e2e4"))
        self.assertEqual(request.get_method(), "POST")

    def test_stream_skips_keepalive_lines_and_parses_events(self):
        payload = b'\n{"type":"gameStart","game":{"id":"x"}}\n\n{"type":"gameFinish"}\n'
        response = FakeResponse(payload)
        api = LichessAPI("token", opener=FakeOpener([response]))
        self.assertEqual(list(api.stream_events()), [
            {"type": "gameStart", "game": {"id": "x"}},
            {"type": "gameFinish"},
        ])
        self.assertTrue(response.closed)

    def test_only_allowlisted_casual_standard_challenges(self):
        adapter = LichessBotAdapter(
            LichessAPI("token", opener=FakeOpener([])),
            allow_users={"TrustedUser"},
            on_message=lambda _message: None,
        )
        self.assertTrue(adapter._casual_standard_challenge({
            "rated": False, "variant": {"key": "standard"}, "speed": "rapid"
        }))
        self.assertFalse(adapter._casual_standard_challenge({
            "rated": True, "variant": {"key": "standard"}, "speed": "rapid"
        }))
        self.assertFalse(adapter._casual_standard_challenge({
            "rated": False, "variant": {"key": "chess960"}, "speed": "rapid"
        }))
        self.assertFalse(adapter._casual_standard_challenge({
            "rated": False, "variant": {"key": "standard"}, "speed": "ultraBullet"
        }))


    def test_game_stream_submits_move_only_on_rookis_turn(self):
        class FakeGameAPI:
            def __init__(self):
                self.submitted = []

            def stream_game(self, _game_id):
                return iter([
                    {
                        "type": "gameFull", "id": "real-game-id",
                        "initialFen": "startpos",
                        "white": {"id": "rooki"}, "black": {"id": "opponent"},
                        "state": {"moves": "", "status": "started"},
                    },
                    {"type": "gameState", "moves": "e2e4", "status": "started"},
                    {"type": "gameState", "moves": "e2e4 e7e5", "status": "draw"},
                ])

            def make_move(self, game_id, uci):
                self.submitted.append((game_id, uci))
                return {"ok": True}

        api = FakeGameAPI()
        adapter = LichessBotAdapter(
            api, allow_users={"opponent"},
            player=AutonomousPlayer(FixedBrain("e2e4")),
            on_message=lambda _message: None,
        )
        adapter.run_game("real-game-id", "rooki")
        self.assertEqual(api.submitted, [("real-game-id", "e2e4")])


    def test_run_uses_game_id_from_game_start_not_challenge_id(self):
        class FakeEventsAPI:
            def __init__(self):
                self.accepted = []
                self.declined = []

            def account(self):
                return {"id": "rooki"}

            def stream_events(self):
                return iter([
                    {
                        "type": "challenge",
                        "challenge": {
                            "id": "challenge-id",
                            "rated": False,
                            "variant": {"key": "standard"},
                            "speed": "rapid",
                            "challenger": {"id": "trusted"},
                        },
                    },
                    {
                        "type": "gameStart",
                        "game": {
                            "id": "actual-game-id",
                            "rated": False,
                            "variant": {"key": "standard"},
                            "speed": "rapid",
                            "opponent": {"id": "trusted"},
                        },
                    },
                ])

            def accept_challenge(self, challenge_id):
                self.accepted.append(challenge_id)
                return {"ok": True}

            def decline_challenge(self, challenge_id):
                self.declined.append(challenge_id)
                return {"ok": True}

        class RecordingAdapter(LichessBotAdapter):
            def run_game(self, game_id, username):
                self.started = (game_id, username)

        api = FakeEventsAPI()
        adapter = RecordingAdapter(api, allow_users={"trusted"}, on_message=lambda _message: None)
        adapter.run()
        self.assertEqual(api.accepted, ["challenge-id"])
        self.assertEqual(api.declined, [])
        self.assertEqual(adapter.started, ("actual-game-id", "rooki"))



    def test_multiple_accepted_challenges_are_tracked_independently(self):
        class FakeEventsAPI:
            def __init__(self):
                self.accepted = []

            def account(self):
                return {"id": "rooki"}

            def stream_events(self):
                def challenge(challenge_id, user):
                    return {
                        "type": "challenge",
                        "challenge": {
                            "id": challenge_id, "rated": False,
                            "variant": {"key": "standard"}, "speed": "rapid",
                            "challenger": {"id": user},
                        },
                    }

                def start(game_id, user):
                    return {
                        "type": "gameStart",
                        "game": {
                            "id": game_id, "rated": False,
                            "variant": {"key": "standard"}, "speed": "rapid",
                            "opponent": {"id": user},
                        },
                    }

                return iter([
                    challenge("challenge-a", "alpha"),
                    challenge("challenge-b", "beta"),
                    start("game-b", "beta"),
                    start("game-a", "alpha"),
                ])

            def accept_challenge(self, challenge_id):
                self.accepted.append(challenge_id)
                return {"ok": True}

            def decline_challenge(self, challenge_id):
                raise AssertionError("An approved challenge should not be declined")

        class RecordingAdapter(LichessBotAdapter):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.started_games = []

            def run_game(self, game_id, username):
                self.started_games.append((game_id, username))

        api = FakeEventsAPI()
        messages = []
        adapter = RecordingAdapter(
            api, allow_users={"alpha", "beta"}, on_message=messages.append
        )
        adapter.run()
        self.assertEqual(api.accepted, ["challenge-a", "challenge-b"])
        self.assertEqual(adapter.started_games, [
            ("game-b", "rooki"), ("game-a", "rooki")
        ])
        self.assertTrue(any("Challenge received from alpha" in m for m in messages))
        self.assertTrue(any("Challenge received from beta" in m for m in messages))

    def test_challenge_with_missing_challenger_id_is_declined_safely(self):
        class FakeEventsAPI:
            def __init__(self):
                self.declined = []

            def account(self):
                return {"id": "rooki"}

            def stream_events(self):
                return iter([{
                    "type": "challenge",
                    "challenge": {
                        "id": "challenge-missing-user",
                        "rated": False,
                        "variant": {"key": "standard"},
                        "speed": "rapid",
                        "challenger": {"id": None},
                    },
                }])

            def decline_challenge(self, challenge_id):
                self.declined.append(challenge_id)

        messages = []
        api = FakeEventsAPI()
        adapter = LichessBotAdapter(api, allow_users={"trusted"}, on_message=messages.append)
        adapter.run()
        self.assertEqual(api.declined, ["challenge-missing-user"])
        self.assertTrue(any("challenger is not allow-listed" in m for m in messages))

    def test_voice_pause_and_resume_control_game_state(self):
        adapter = LichessBotAdapter(
            LichessAPI("token", opener=FakeOpener([])),
            allow_users={"opponent"}, on_message=lambda _message: None,
        )
        adapter.handle_voice_command(VoiceCommand("pause"))
        self.assertTrue(adapter._paused.is_set())
        adapter.handle_voice_command(VoiceCommand("resume"))
        self.assertFalse(adapter._paused.is_set())


if __name__ == "__main__":
    unittest.main()
