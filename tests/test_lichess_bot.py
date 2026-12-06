import io
import json
import unittest

import chess

from rooki.autonomous import AutonomousPlayer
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


if __name__ == "__main__":
    unittest.main()
