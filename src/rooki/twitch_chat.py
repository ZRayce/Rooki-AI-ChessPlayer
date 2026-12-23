"""Moderated, rate-limited Twitch EventSub chat integration for Rooki.

Uses EventSub WebSocket + Helix chat APIs. Public chat is treated as untrusted
input: read-only chess queries are rate-limited and filtered; pause/resume/mute
require broadcaster or moderator badges; chat can never execute desktop actions.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from typing import Callable, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .guardrails import trusted_twitch_controller


class TwitchAPIError(RuntimeError):
    pass


def parse_chat_command(message: str) -> str | None:
    parts = message.strip().split()
    if len(parts) < 2 or parts[0].casefold() != "!rooki":
        return None
    command = parts[1].casefold()
    return (
        command
        if command in {
            "help", "status", "pause", "resume", "eval", "opening", "lastmove", "mute", "unmute",
            "clip", "stats", "hint", "hype", "roast", "evil", "normal",
        }
        else None
    )


class ChatModerationGuard:
    """Rate limits, blocklist/allowlist filtering, and emergency chat mute."""

    def __init__(
        self,
        *,
        user_cooldown_seconds: float = 5.0,
        global_cooldown_seconds: float = 1.0,
        blocked_users: Iterable[str] = (),
        blocked_terms: Iterable[str] = (),
    ) -> None:
        self.user_cooldown_seconds = max(0.0, float(user_cooldown_seconds))
        self.global_cooldown_seconds = max(0.0, float(global_cooldown_seconds))
        self.blocked_users = {u.strip().casefold() for u in blocked_users if u.strip()}
        self.blocked_terms = tuple(t.strip().casefold() for t in blocked_terms if t.strip())
        self.muted = False
        self._last_global = 0.0
        self._last_by_user: dict[str, float] = {}

    def check(
        self,
        user_id: str,
        user_login: str,
        text: str,
        *,
        is_moderator: bool = False,
        now: float | None = None,
    ) -> tuple[bool, str]:
        current = time.monotonic() if now is None else float(now)
        if not is_moderator:
            if self.muted:
                return False, "chat replies are muted"
            if user_id.casefold() in self.blocked_users or user_login.casefold() in self.blocked_users:
                return False, "user is blocked"
            lowered = text.casefold()
            if any(term in lowered for term in self.blocked_terms):
                return False, "message matched moderation filter"
            if self._last_global > 0 and (current - self._last_global) < self.global_cooldown_seconds:
                return False, "global rate limit"
            last_user = self._last_by_user.get(user_id, 0.0)
            if last_user > 0 and (current - last_user) < self.user_cooldown_seconds:
                return False, "per-user rate limit"
        self._last_global = current
        if user_id:
            self._last_by_user[user_id] = current
        return True, "allowed"


class TwitchChatClient:
    def __init__(
        self,
        client_id: str,
        access_token: str,
        channel: str,
        *,
        on_pause: Callable[[], None] = lambda: None,
        on_resume: Callable[[], None] = lambda: None,
        get_status: Callable[[], str] = lambda: "ready",
        get_eval: Callable[[], str] = lambda: "no verified evaluation yet",
        get_opening: Callable[[], str] = lambda: "no named opening yet",
        get_last_move: Callable[[], str] = lambda: "no verified moves yet",
        on_message: Callable[[str], None] = print,
        moderation: ChatModerationGuard | None = None,
    ) -> None:
        if not client_id or not access_token or not channel:
            raise ValueError("Twitch client ID, access token, and channel are required.")
        self.client_id = client_id.strip()
        self.access_token = access_token.removeprefix("oauth:").strip()
        self.channel = channel.strip().lstrip("@").casefold()
        self.on_pause = on_pause
        self.on_resume = on_resume
        self.get_status = get_status
        self.get_eval = get_eval
        self.get_opening = get_opening
        self.get_last_move = get_last_move
        self.on_message = on_message
        self.moderation = moderation or ChatModerationGuard(
            user_cooldown_seconds=0.0, global_cooldown_seconds=0.0
        )
        self.sender_id = ""
        self.broadcaster_id = ""

    def _api(self, method: str, path: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = Request(
            "https://api.twitch.tv/helix" + path,
            data=data,
            method=method,
            headers={
                "Client-Id": self.client_id,
                "Authorization": f"Bearer {self.access_token}",
                "Accept": "application/json",
                **({"Content-Type": "application/json"} if data is not None else {}),
            },
        )
        try:
            with urlopen(request, timeout=20) as response:
                raw = response.read()
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise TwitchAPIError(f"Twitch returned HTTP {exc.code}: {detail}") from exc
        except URLError as exc:
            raise TwitchAPIError(f"Could not reach Twitch: {exc.reason}") from exc
        try:
            result = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TwitchAPIError("Twitch returned invalid JSON.") from exc
        if not isinstance(result, dict):
            raise TwitchAPIError("Twitch returned an unexpected response.")
        return result

    def _prepare_accounts(self) -> None:
        current = self._api("GET", "/users")
        current_users = current.get("data") or []
        if not current_users:
            raise TwitchAPIError("The Twitch token did not identify a user.")
        self.sender_id = str(current_users[0].get("id", ""))
        sender_login = str(current_users[0].get("login", "")).casefold()

        target = self._api("GET", "/users?" + urlencode({"login": self.channel}))
        target_users = target.get("data") or []
        if not target_users:
            raise TwitchAPIError(f"Twitch channel {self.channel!r} was not found.")
        self.broadcaster_id = str(target_users[0].get("id", ""))
        if sender_login != self.channel:
            raise TwitchAPIError(
                "This starter integration uses the broadcaster's own Twitch account token. "
                "The token login must match --channel."
            )

    def _subscribe(self, session_id: str) -> None:
        self._api(
            "POST",
            "/eventsub/subscriptions",
            {
                "type": "channel.chat.message",
                "version": "1",
                "condition": {
                    "broadcaster_user_id": self.broadcaster_id,
                    "user_id": self.sender_id,
                },
                "transport": {"method": "websocket", "session_id": session_id},
            },
        )

    def _send(self, message: str) -> None:
        if not message:
            return
        self._api(
            "POST",
            "/chat/messages",
            {
                "broadcaster_id": self.broadcaster_id,
                "sender_id": self.sender_id,
                "message": message[:500],
            },
        )

    def _handle_event(self, event: dict) -> str | None:
        message = (event.get("message") or {}).get("text", "")
        command = parse_chat_command(message)
        if command is None:
            return None

        user_id = str(event.get("chatter_user_id", ""))
        user_login = str(event.get("chatter_user_login", ""))
        badges = event.get("badges") or []
        is_moderator = trusted_twitch_controller(user_id, self.broadcaster_id, badges)

        allowed, _reason = self.moderation.check(
            user_id, user_login, message, is_moderator=is_moderator
        )
        if not allowed:
            return None

        if command == "help":
            return "Commands: !rooki status | eval | opening | lastmove | (mods: pause / resume / mute)"
        if command == "status":
            return f"I'm {self.get_status()} right now. ✨"
        if command == "eval":
            return f"Verified eval: {self.get_eval()}"
        if command == "opening":
            return f"Opening: {self.get_opening()}"
        if command == "lastmove":
            return f"Last verified move: {self.get_last_move()}"
        if command == "mute":
            if not is_moderator:
                return "Only the broadcaster or a moderator can mute chat replies."
            self.moderation.muted = True
            return "Chat replies muted by moderator."
        if command == "unmute":
            if not is_moderator:
                return "Only the broadcaster or a moderator can unmute chat replies."
            self.moderation.muted = False
            return "Chat replies are back on!"
        if command == "pause":
            if not is_moderator:
                return "Only the broadcaster or a moderator can pause me."
            self.on_pause()
            return "Okay chat, I'm pausing my moves. 💜"
        if command == "resume":
            if not is_moderator:
                return "Only the broadcaster or a moderator can resume me."
            self.on_resume()
            return "I'm back! Let's keep playing. ♟️"
        return None

    async def run(self) -> None:
        try:
            from websockets.asyncio.client import connect
            from websockets.exceptions import ConnectionClosed
        except ImportError as exc:
            raise RuntimeError('Install Twitch support with: pip install -e ".[twitch]"') from exc

        self._prepare_accounts()
        self.on_message(f"Connected to Twitch chat: #{self.channel}")
        default_url = "wss://eventsub.wss.twitch.tv/ws"
        url = default_url
        needs_subscription = True
        websocket = None

        try:
            while True:
                try:
                    websocket = await connect(url, ping_interval=30, ping_timeout=30)
                    first = json.loads(await websocket.recv())
                    metadata = first.get("metadata") or {}
                    if metadata.get("message_type") != "session_welcome":
                        raise TwitchAPIError("Twitch did not send an EventSub session_welcome message.")
                    session_id = (first.get("payload") or {}).get("session", {}).get("id")
                    if not session_id:
                        raise TwitchAPIError("Twitch welcome message did not include a session ID.")
                    if needs_subscription:
                        await asyncio.to_thread(self._subscribe, session_id)
                        needs_subscription = False
                        self.on_message("Rooki is listening to Twitch chat.")

                    while True:
                        raw = await websocket.recv()
                        packet = json.loads(raw)
                        meta = packet.get("metadata") or {}
                        kind = meta.get("message_type")
                        if kind == "session_reconnect":
                            reconnect_url = (packet.get("payload") or {}).get("session", {}).get("reconnect_url")
                            if not reconnect_url:
                                raise TwitchAPIError("Twitch requested reconnect without a URL.")
                            replacement = await connect(reconnect_url, ping_interval=30, ping_timeout=30)
                            welcome = json.loads(await replacement.recv())
                            welcome_type = (welcome.get("metadata") or {}).get("message_type")
                            if welcome_type != "session_welcome":
                                await replacement.close()
                                raise TwitchAPIError("Twitch reconnect did not complete its welcome handshake.")
                            await websocket.close()
                            websocket = replacement
                            url = reconnect_url
                            continue
                        if kind != "notification":
                            continue
                        payload = packet.get("payload") or {}
                        subscription = payload.get("subscription") or {}
                        if subscription.get("type") != "channel.chat.message":
                            continue
                        reply = self._handle_event(payload.get("event") or {})
                        if reply:
                            await asyncio.to_thread(self._send, reply)
                except ConnectionClosed:
                    self.on_message("Twitch chat disconnected; reconnecting...")
                    if websocket is not None:
                        await websocket.close()
                    websocket = None
                    url = default_url
                    needs_subscription = True
                    await asyncio.sleep(5)
        finally:
            if websocket is not None:
                await websocket.close()


async def _run_from_environment(channel: str | None) -> None:
    client_id = os.environ.get("TWITCH_CLIENT_ID", "")
    token = os.environ.get("TWITCH_ACCESS_TOKEN", "")
    channel_name = channel or os.environ.get("TWITCH_CHANNEL", "")
    client = TwitchChatClient(
        client_id,
        token,
        channel_name,
        moderation=ChatModerationGuard(user_cooldown_seconds=4.0, global_cooldown_seconds=1.0),
    )
    await client.run()


def main() -> None:
    from .config import load_env_file

    load_env_file()
    parser = argparse.ArgumentParser(description="Connect Rooki to Twitch chat using EventSub.")
    parser.add_argument("--channel", help="Twitch channel login; defaults to TWITCH_CHANNEL.")
    args = parser.parse_args()
    try:
        asyncio.run(_run_from_environment(args.channel))
    except KeyboardInterrupt:
        print("\nRooki: Bye chat! 💜")
    except (TwitchAPIError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
