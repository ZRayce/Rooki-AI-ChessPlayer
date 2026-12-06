"""Official Lichess Bot API adapter for Rooki.

Only Bot accounts can use these endpoints. Tokens are read from the environment;
never put credentials in source code or commit them.
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
import json
import os
import sys
import threading
from pathlib import Path
from typing import Callable, Iterator
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

import chess

from .autonomous import AutonomousPlayer, MovePlan
from .archive import archive_game
from .brain import BeginnerBrain
from .memory import RookiMemory
from .personality import RookiPersonality
from .guardrails import challenge_decision, move_submission_decision, voice_command_allowed
from .allowlist import resolve_allowlist


class LichessAPIError(RuntimeError):
    """An HTTP/API error returned by Lichess."""


class LichessAPI:
    def __init__(self, token: str, *, base_url: str = "https://lichess.org",
                 opener: Callable = urlopen, timeout: float = 30.0) -> None:
        if not token or not token.strip():
            raise ValueError("A Lichess API token is required.")
        self._token = token.strip()
        self.base_url = base_url.rstrip("/")
        self._opener = opener
        self.timeout = timeout

    def _request(self, method: str, path: str, data: dict | None = None):
        body = urlencode(data).encode("utf-8") if data is not None else None
        request = Request(
            self.base_url + path,
            data=body,
            method=method,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Accept": "application/json",
                "User-Agent": "Rooki-Chess-Streamer/1.0",
                **({"Content-Type": "application/x-www-form-urlencoded"} if body is not None else {}),
            },
        )
        try:
            return self._opener(request, timeout=self.timeout)
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise LichessAPIError(f"Lichess returned HTTP {exc.code}: {detail}") from exc
        except URLError as exc:
            raise LichessAPIError(f"Could not reach Lichess: {exc.reason}") from exc

    def request_json(self, method: str, path: str, data: dict | None = None) -> dict:
        with self._request(method, path, data) as response:
            raw = response.read()
        if not raw:
            return {}
        try:
            result = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise LichessAPIError("Lichess returned an invalid JSON response.") from exc
        if not isinstance(result, dict):
            raise LichessAPIError("Lichess returned an unexpected response shape.")
        return result

    def stream_json(self, path: str) -> Iterator[dict]:
        request = Request(
            self.base_url + path,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Accept": "application/x-ndjson",
                "User-Agent": "Rooki-Chess-Streamer/1.0",
            },
        )
        try:
            response = self._opener(request, timeout=None)
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise LichessAPIError(f"Lichess returned HTTP {exc.code}: {detail}") from exc
        except URLError as exc:
            raise LichessAPIError(f"Could not connect to Lichess stream: {exc.reason}") from exc

        try:
            for raw_line in response:
                line = raw_line.decode("utf-8").strip() if isinstance(raw_line, bytes) else raw_line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise LichessAPIError("Lichess sent malformed NDJSON.") from exc
                if isinstance(event, dict):
                    yield event
        finally:
            response.close()

    def account(self) -> dict:
        return self.request_json("GET", "/api/account")

    def upgrade_account_to_bot(self) -> dict:
        """Upgrade a fresh Lichess account to a Bot account (irreversible)."""
        return self.request_json("POST", "/api/bot/account/upgrade", {})

    def accept_challenge(self, challenge_id: str) -> dict:
        return self.request_json("POST", f"/api/challenge/{quote(challenge_id, safe='')}/accept", {})

    def decline_challenge(self, challenge_id: str) -> dict:
        return self.request_json("POST", f"/api/challenge/{quote(challenge_id, safe='')}/decline", {})

    def make_move(self, game_id: str, uci: str) -> dict:
        try:
            chess.Move.from_uci(uci)
        except ValueError as exc:
            raise ValueError(f"Invalid UCI move: {uci!r}") from exc
        return self.request_json(
            "POST",
            f"/api/bot/game/{quote(game_id, safe='')}/move/{quote(uci, safe='')}",
            {},
        )

    def stream_events(self) -> Iterator[dict]:
        return self.stream_json("/api/stream/event")

    def stream_game(self, game_id: str) -> Iterator[dict]:
        return self.stream_json(f"/api/bot/game/stream/{quote(game_id, safe='')}")


@dataclass(frozen=True)
class LichessGame:
    game_id: str
    board: chess.Board
    player_color: bool
    status: str


def board_from_lichess_state(initial_fen: str, moves: str) -> chess.Board:
    """Rebuild an authoritative board from Lichess' initial FEN and UCI move list."""
    board = chess.Board() if initial_fen in ("", "startpos", None) else chess.Board(initial_fen)
    for uci in moves.split():
        try:
            move = chess.Move.from_uci(uci)
        except ValueError as exc:
            raise LichessAPIError(f"Invalid move in Lichess game stream: {uci}") from exc
        if move not in board.legal_moves:
            raise LichessAPIError(f"Lichess stream contains an illegal move: {uci}")
        board.push(move)
    return board


def game_from_full_event(event: dict, username: str) -> LichessGame:
    if event.get("type") != "gameFull":
        raise ValueError("Expected a gameFull event.")
    white = event.get("white") or {}
    black = event.get("black") or {}
    username = username.casefold()
    if str(white.get("id", "")).casefold() == username:
        color = chess.WHITE
    elif str(black.get("id", "")).casefold() == username:
        color = chess.BLACK
    else:
        raise LichessAPIError("The authenticated account is not a player in this game.")
    state = event.get("state") or {}
    board = board_from_lichess_state(event.get("initialFen", "startpos"), state.get("moves", ""))
    return LichessGame(event["id"], board, color, state.get("status", "started"))


class LichessBotAdapter:
    """Challenge-only Bot API runner using Rooki's shared beginner move planner."""

    def __init__(self, api: LichessAPI, *, allow_users: set[str],
                 player: AutonomousPlayer | None = None,
                 on_message: Callable[[str], None] = print,
                 voice_model: Path | None = None,
                 personality: RookiPersonality | None = None,
                 memory: RookiMemory | None = None,
                 on_mood: Callable[[str], None] | None = None) -> None:
        self.api = api
        self.allow_users = {name.casefold() for name in allow_users}
        self.memory = memory or RookiMemory()
        self.player = player or AutonomousPlayer(BeginnerBrain(memory=self.memory))
        self.personality = personality or RookiPersonality(memory=self.memory)
        self.on_message = on_message
        self.on_mood = on_mood or (lambda _mood: None)
        self.voice_model = Path(voice_model) if voice_model else None
        self._paused = threading.Event()
        self._stop = threading.Event()
        self._speech = None

    def _say(self, message: str) -> None:
        self.on_message(message)
        mood = getattr(self.personality, "mood", "happy")
        try:
            self.on_mood(mood)
        except Exception:
            pass
        if self._speech is not None:
            try:
                self._speech.speak(message, mood=mood)
            except Exception as exc:
                self.on_message(f"Rooki TTS warning: {exc}")

    def handle_voice_command(self, command) -> None:
        if not voice_command_allowed(command.name):
            self._say("I don't recognize that as an approved control command.")
            return
        if command.name == "pause":
            self._paused.set()
            self._say("Okay, I'll hold my moves. Say resume when you're ready.")
        elif command.name == "resume":
            self._paused.clear()
            self._say("I'm back! I'll wait for my turn.")
        elif command.name == "status":
            state = "paused" if self._paused.is_set() else "ready"
            self._say(f"I'm {state}. Lichess decides whose turn it is.")
        elif command.name == "help":
            self._say("You can say pause, resume, or status. Say Hey Rooki first, or tap F2.")
        elif command.name == "set_color":
            self._say("Lichess assigns my color for each game, so I'll play the side the server gives me.")

    def _voice_worker(self) -> None:
        try:
            from .voice import SpeechOutput, VoskVoiceListener
            try:
                self._speech = SpeechOutput()
            except RuntimeError as exc:
                self.on_message(str(exc) + " Voice commands will still work without spoken replies.")
            listener = VoskVoiceListener(self.voice_model, self.handle_voice_command)
            listener.run(self._stop)
        except Exception as exc:
            self.on_message(f"Rooki voice listener stopped: {exc}")

    @staticmethod
    def _casual_standard_challenge(challenge: dict) -> bool:
        return (
            challenge.get("rated") is False
            and (challenge.get("variant") or {}).get("key") == "standard"
            and challenge.get("speed") != "ultraBullet"
        )

    def run_game(self, game_id: str, username: str) -> None:
        initial_fen = "startpos"
        player_color = None
        last_planned_position = None
        last_own_move = None
        previous_move_count = 0
        greeted = False
        white_name = "White"
        black_name = "Black"

        for event in self.api.stream_game(game_id):
            if self._stop.is_set():
                return
            while self._paused.is_set() and not self._stop.is_set():
                self._stop.wait(0.1)
            if self._stop.is_set():
                return
            kind = event.get("type")
            if kind == "gameFull":
                game = game_from_lichess_state_event(event, username)
                initial_fen = event.get("initialFen", "startpos")
                player_color = game.player_color
                white_player = event.get("white") or {}
                black_player = event.get("black") or {}
                white_name = white_player.get("name") or white_player.get("id") or "White"
                black_name = black_player.get("name") or black_player.get("id") or "Black"
                opponent_name = black_name if player_color == chess.WHITE else white_name
                if hasattr(self.memory, "remember"):
                    try:
                        self.memory.remember(
                            f"Played a game against {opponent_name}",
                            category="opponent", importance=0.35,
                        )
                    except Exception:
                        pass  # Notebook failures must not interrupt a live game.
                state = event.get("state") or {}
                if not greeted:
                    self._say(self.personality.game_start())
                    greeted = True
            elif kind == "gameState" and player_color is not None:
                state = event
            elif kind in {"chatLine", "opponentGone"}:
                continue
            else:
                continue

            status = state.get("status", "started")
            if player_color is None:
                continue

            move_list = state.get("moves", "").split()
            board = board_from_lichess_state(initial_fen, state.get("moves", ""))
            if status != "started":
                try:
                    archived = archive_game(
                        board, state, white_name=white_name, black_name=black_name,
                        memory=self.memory, rooki_color=player_color,
                    )
                    winner = state.get("winner")
                    rooki_color_name = "white" if player_color == chess.WHITE else "black"
                    if winner == rooki_color_name:
                        self._say(self.personality.victory_reaction())
                    else:
                        self._say(self.personality.game_end(status))
                    self._say(f"Saved game #{archived.game_id} to my notebook.")
                    for lesson in archived.lessons:
                        self._say(f"Notebook note: {lesson}")
                except Exception as exc:
                    self._say(f"Game ended, but I couldn't save the review: {exc}")
                return
            if len(move_list) > previous_move_count:
                latest_uci = move_list[-1]
                if latest_uci != last_own_move and board.move_stack:
                    previous = board.copy()
                    last_move = previous.pop()
                    self._say(self.personality.opponent_move(previous.san(last_move)))
                previous_move_count = len(move_list)
            if board.is_game_over() or board.turn != player_color:
                continue
            while self._paused.is_set() and not self._stop.is_set():
                self._stop.wait(0.1)
            if self._stop.is_set():
                return
            current_key = (board.fen(), board.turn)
            if current_key == last_planned_position:
                continue

            plan: MovePlan = self.player.plan_move(
                board, "white" if player_color == chess.WHITE else "black"
            )
            # Guard against stale state immediately before submitting.
            while self._paused.is_set() and not self._stop.is_set():
                self._stop.wait(0.1)
            if self._stop.is_set():
                return
            if (board.fen(), board.turn) != current_key:
                continue
            decision = move_submission_decision(board, plan, player_color)
            if not decision.allowed:
                self._say(f"I stopped before moving: {decision.reason}.")
                continue
            self.api.make_move(game_id, plan.uci)
            last_planned_position = current_key
            last_own_move = plan.uci
            previous_move_count = len(move_list) + 1
            self._say(self.personality.own_move(board, chess.Move.from_uci(plan.uci)))

    def run(self) -> None:
        if self.voice_model is not None:
            voice_thread = threading.Thread(target=self._voice_worker, daemon=True)
            voice_thread.start()
        account = self.api.account()
        username = account.get("id")
        if not username:
            raise LichessAPIError("Could not read the authenticated Lichess username.")
        self.on_message(f"Connected to Lichess as {username}.")
        if not self.allow_users:
            raise ValueError("No challenge allow-list configured. Add --allow-user USER before running.")

        self.on_message("Waiting for casual standard challenges from approved users...")
        # Multiple accepted challenges may be in flight before their gameStart events arrive.
        pending_challengers: set[str] = set()
        for event in self.api.stream_events():
            kind = event.get("type")
            if kind == "challenge":
                challenge = event.get("challenge") or {}
                challenge_id = challenge.get("id")
                challenger = str((challenge.get("challenger") or {}).get("id") or "").casefold()
                if not challenge_id:
                    self.on_message("Received a Lichess challenge event without a challenge ID; ignoring it.")
                    continue
                decision = challenge_decision(challenge, self.allow_users)
                variant = (challenge.get("variant") or {}).get("key", "unknown")
                speed = challenge.get("speed", "unknown")
                mode = "rated" if challenge.get("rated") is True else "casual" if challenge.get("rated") is False else "unspecified"
                self.on_message(
                    f"Challenge received from {challenger or 'unknown'} ({mode}, {variant}, {speed})."
                )
                if not decision.allowed:
                    self.api.decline_challenge(challenge_id)
                    self.on_message(f"Declined challenge {challenge_id}: {decision.reason}.")
                    continue
                self.api.accept_challenge(challenge_id)
                pending_challengers.add(challenger)
                self.on_message(
                    f"Accepted casual challenge from {challenger}; waiting for its gameStart event."
                )
            elif kind == "gameStart":
                game_info = event.get("game") or {}
                game_id = game_info.get("id")
                opponent = str((game_info.get("opponent") or {}).get("id") or "").casefold()
                if not game_id or opponent not in pending_challengers:
                    continue
                variant = (game_info.get("variant") or {}).get("key")
                if (game_info.get("rated") is not False or variant != "standard"
                        or game_info.get("speed") == "ultraBullet"):
                    pending_challengers.discard(opponent)
                    self.on_message(
                        f"Skipped game {game_id}: it did not match the casual standard safety checks."
                    )
                    continue
                pending_challengers.discard(opponent)
                self.on_message(f"Game {game_id} started. Rooki is joining!")
                self.run_game(game_id, username)
            elif kind in {"challengeCanceled", "challengeDeclined"}:
                challenge = event.get("challenge") or {}
                challenger = str((challenge.get("challenger") or {}).get("id") or "").casefold()
                if challenger:
                    pending_challengers.discard(challenger)
                self.on_message(f"A pending Lichess challenge was {kind.removeprefix('challenge').lower()}.")


def game_from_lichess_state_event(event: dict, username: str) -> LichessGame:
    """Small named wrapper kept separate to make the stream's initial event explicit."""
    return game_from_full_event(event, username)


def main() -> None:
    from .config import load_env_file
    from .logging_setup import configure_logging

    load_env_file()
    logger = configure_logging()
    parser = argparse.ArgumentParser(description="Run Rooki as an official Lichess Bot API account.")
    parser.add_argument("--allow-user", action="append", default=[],
                        help="Add a trusted Lichess challenger (repeatable; saved locally).")
    parser.add_argument("--allowlist-file", type=Path, default=Path("data/lichess_allowlist.json"),
                        help="Local trusted challenger list (default: data/lichess_allowlist.json).")
    parser.add_argument("--token-env", default="LICHESS_BOT_TOKEN",
                        help="Environment variable containing a bot:play token.")
    parser.add_argument("--upgrade-account", action="store_true",
                        help="Upgrade this fresh Lichess account to a Bot account, then exit.")
    parser.add_argument("--voice-model", type=Path,
                        default=os.environ.get("ROOKI_VOSK_MODEL") or None,
                        help="Path to an extracted Vosk model folder; defaults to ROOKI_VOSK_MODEL.")
    parser.add_argument("--twitch", action="store_true",
                        help="Connect Twitch EventSub chat using TWITCH_* environment variables.")
    parser.add_argument("--overlay", action="store_true",
                        help="Serve a local OBS browser-source overlay on 127.0.0.1.")
    parser.add_argument("--overlay-port", type=int, default=8765,
                        help="Local OBS overlay port (default: 8765).")
    args = parser.parse_args()
    token = os.environ.get(args.token_env)
    if not token:
        parser.error(f"Set {args.token_env} to a Lichess bot:play token first.")
    overlay_server = None
    overlay_state = None
    try:
        api = LichessAPI(token)
        if args.upgrade_account:
            api.upgrade_account_to_bot()
            print("Lichess account upgraded to Bot account.")
            return
        if args.overlay:
            from .stream_overlay import OverlayState, create_overlay_server

            overlay_state = OverlayState()
            overlay_server = create_overlay_server(overlay_state, port=args.overlay_port)
            overlay_thread = threading.Thread(
                target=overlay_server.serve_forever,
                name="rooki-obs-overlay",
                daemon=True,
            )
            overlay_thread.start()
            logger.info("OBS browser source ready: http://127.0.0.1:%s/overlay", args.overlay_port)

        def notify(message: str) -> None:
            logger.info("%s", message)
            if overlay_state is not None:
                status = None
                lowered = message.casefold()
                if "connected to lichess" in lowered:
                    status = "Connected"
                elif "waiting for" in lowered:
                    status = "Waiting"
                elif "game " in lowered and "started" in lowered:
                    status = "Playing"
                elif "game ended" in lowered or "saved game" in lowered:
                    status = "Review"
                overlay_state.update(status=status, message=message)

        allow_users = resolve_allowlist(
            args.allowlist_file,
            args.allow_user,
            interactive=bool(sys.stdin and sys.stdin.isatty()),
        )
        logger.info("Loaded %d trusted Lichess challenger account(s).", len(allow_users))
        adapter = LichessBotAdapter(
            api,
            allow_users=allow_users,
            voice_model=args.voice_model,
            on_message=notify,
            on_mood=(lambda mood: overlay_state.update(mood=mood)) if overlay_state is not None else None,
        )
        if args.twitch:
            from .twitch_chat import TwitchChatClient
            twitch = TwitchChatClient(
                os.environ.get("TWITCH_CLIENT_ID", ""),
                os.environ.get("TWITCH_ACCESS_TOKEN", ""),
                os.environ.get("TWITCH_CHANNEL", ""),
                on_pause=adapter._paused.set,
                on_resume=adapter._paused.clear,
                get_status=lambda: "paused" if adapter._paused.is_set() else "playing",
                on_message=adapter._say,
            )

            def run_twitch() -> None:
                try:
                    asyncio.run(twitch.run())
                except Exception as exc:
                    logger.exception("Rooki Twitch chat stopped: %s", exc)

            threading.Thread(target=run_twitch, daemon=True).start()
        adapter.run()
    except KeyboardInterrupt:
        print("\nRooki: Okay, I'm taking a break!")
    except (LichessAPIError, ValueError) as exc:
        logger.exception("Rooki could not start: %s", exc)
        raise SystemExit(1)
    finally:
        if overlay_server is not None:
            overlay_server.shutdown()
            overlay_server.server_close()


if __name__ == "__main__":
    main()
