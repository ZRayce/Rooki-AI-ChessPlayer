"""Unified multi-platform live stream chat adapters (Twitch, YouTube Live, Kick, Local Simulator).

Designed for effortless setup and safe operation:
- Twitch Read-Only Mode: connects via official Twitch WebSocket IRC as an anonymous
  `justinfan` viewer with ZERO tokens or API keys required!
- Twitch Full Mode: uses official EventSub WebSocket + Helix Chat API when credentials
  are present in `.env`, allowing Rooki to both read and post replies in chat.
- YouTube Live: polls official YouTube Data API v3 `liveChat/messages` using an API key
  (read-only) and optionally posts replies when `YOUTUBE_ACCESS_TOKEN` is configured.
- Kick: connects to Kick's public Pusher WebSocket chatroom with ZERO API keys required
  for reading, and optionally posts replies via Kick's official public API when
  `KICK_ACCESS_TOKEN` is configured.
- Local Simulator: offline in-memory chat feed for instant testing before going live.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
import random
import re
import threading
import time
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

from .guardrails import trusted_twitch_controller
from .twitch_chat import TwitchAPIError, TwitchChatClient


@dataclass(frozen=True)
class ChatMessage:
    """Normalized viewer comment from any supported streaming platform."""

    platform: str          # "twitch" | "youtube" | "kick" | "simulator"
    channel: str
    author: str
    author_id: str
    text: str
    is_moderator: bool = False
    is_broadcaster: bool = False
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    raw_id: str = ""


ChatCallback = Callable[[ChatMessage], str | None]
StatusCallback = Callable[[str], None]


def extract_youtube_video_id(value: str) -> str:
    """Accept a full YouTube URL, live link, shorts link, or bare 11-char video ID."""
    raw = value.strip()
    if not raw:
        raise ValueError("Enter a YouTube Live URL or video ID.")
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", raw):
        return raw
    parsed = urlparse(raw)
    host = (parsed.netloc or "").casefold()
    if "youtu.be" in host:
        vid = parsed.path.strip("/").split("/")[0]
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
            return vid
    if "youtube.com" in host:
        qs = parse_qs(parsed.query)
        if "v" in qs and qs["v"]:
            vid = qs["v"][0]
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
                return vid
        parts = [p for p in parsed.path.split("/") if p]
        for idx, part in enumerate(parts):
            if part in {"live", "embed", "shorts"} and idx + 1 < len(parts):
                vid = parts[idx + 1]
                if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
                    return vid
    raise ValueError(
        f"Could not extract a YouTube video ID from {value!r}. "
        "Paste your YouTube Live watch URL (e.g. https://www.youtube.com/watch?v=...) or 11-char ID."
    )


def parse_twitch_irc_privmsg(raw_line: str, channel: str) -> ChatMessage | None:
    """Parse an IRCv3 Twitch PRIVMSG line (with optional tags) into a ChatMessage."""
    line = raw_line.strip()
    if " PRIVMSG " not in line:
        return None
    tags: dict[str, str] = {}
    rest = line
    if rest.startswith("@"):
        tag_part, _, rest = rest[1:].partition(" ")
        for pair in tag_part.split(";"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                tags[k] = v

    # Format: :user!user@user.tmi.twitch.tv PRIVMSG #channel :message text
    match = re.match(r"^:([^!\s]+)![^\s]+\s+PRIVMSG\s+#?([^\s]+)\s+:(.*)$", rest)
    if not match:
        return None
    login, msg_channel, text = match.group(1), match.group(2), match.group(3)
    display_name = tags.get("display-name") or login
    user_id = tags.get("user-id") or login.casefold()
    badges_raw = tags.get("badges", "")
    is_broadcaster = "broadcaster/" in badges_raw or login.casefold() == channel.casefold()
    is_mod = is_broadcaster or "moderator/" in badges_raw or tags.get("mod") == "1"
    return ChatMessage(
        platform="twitch",
        channel=msg_channel.casefold(),
        author=display_name,
        author_id=user_id,
        text=text.strip(),
        is_moderator=is_mod,
        is_broadcaster=is_broadcaster,
        raw_id=tags.get("id", ""),
    )


class TwitchReadOnlyIRCAdapter:
    """Zero-token Twitch live chat reader over official Twitch WebSocket IRC.

    Connects anonymously as `justinfanNNNNN` so users can connect Rooki to any
    Twitch chat in 5 seconds by entering ONLY their channel name!
    """

    IRC_WS_URL = "wss://irc-ws.chat.twitch.tv:443"

    def __init__(
        self,
        channel: str,
        *,
        on_chat: ChatCallback,
        on_status: StatusCallback = print,
    ) -> None:
        clean = channel.strip().lstrip("#@").casefold()
        if not clean or not re.fullmatch(r"[a-z0-9_]{2,32}", clean):
            raise ValueError("Enter a valid Twitch channel name (letters, numbers, underscores).")
        self.channel = clean
        self.on_chat = on_chat
        self.on_status = on_status

    async def run(self, stop_event: threading.Event) -> None:
        try:
            from websockets.asyncio.client import connect
            from websockets.exceptions import ConnectionClosed
        except ImportError as exc:
            raise RuntimeError('Install WebSocket support with: pip install -e ".[twitch]"') from exc

        nick = f"justinfan{random.randint(10000, 99999)}"
        while not stop_event.is_set():
            ws = None
            try:
                self.on_status(f"Connecting to Twitch #{self.channel} (zero-token read mode)…")
                ws = await connect(self.IRC_WS_URL, ping_interval=30, ping_timeout=30)
                await ws.send("CAP REQ :twitch.tv/tags twitch.tv/commands")
                await ws.send("PASS SCHMOOPIIE")
                await ws.send(f"NICK {nick}")
                await ws.send(f"JOIN #{self.channel}")
                self.on_status(f"Connected to Twitch #{self.channel} (reading live comments)")

                while not stop_event.is_set():
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    except asyncio.TimeoutError:
                        continue
                    for line in str(raw).splitlines():
                        if line.startswith("PING"):
                            await ws.send(line.replace("PING", "PONG", 1))
                            continue
                        msg = parse_twitch_irc_privmsg(line, self.channel)
                        if msg is not None and msg.text:
                            self.on_chat(msg)
            except ConnectionClosed:
                if not stop_event.is_set():
                    self.on_status("Twitch chat disconnected; reconnecting in 4s…")
                    await asyncio.sleep(4)
            except Exception as exc:
                if not stop_event.is_set():
                    self.on_status(f"Twitch IRC error: {exc}")
                    await asyncio.sleep(5)
            finally:
                if ws is not None:
                    try:
                        await ws.close()
                    except Exception:
                        pass


class TwitchEventSubAdapter:
    """Full read + write Twitch EventSub/Helix adapter bridging into unified ChatMessage."""

    def __init__(
        self,
        client_id: str,
        access_token: str,
        channel: str,
        *,
        on_chat: ChatCallback,
        on_status: StatusCallback = print,
        allow_chat_replies: bool = True,
    ) -> None:
        self.allow_chat_replies = allow_chat_replies
        self.on_chat = on_chat
        self.on_status = on_status
        self._client = TwitchChatClient(
            client_id,
            access_token,
            channel,
            on_message=on_status,
        )

        # Override _handle_event to feed every chat message through unified on_chat!
        def unified_handle(event: dict) -> str | None:
            text = str((event.get("message") or {}).get("text", "")).strip()
            if not text:
                return None
            user_id = str(event.get("chatter_user_id", ""))
            author = str(event.get("chatter_user_name") or event.get("chatter_user_login") or "viewer")
            badges = event.get("badges") or []
            is_broadcaster = bool(user_id and user_id == self._client.broadcaster_id)
            is_mod = trusted_twitch_controller(user_id, self._client.broadcaster_id, badges)
            msg = ChatMessage(
                platform="twitch",
                channel=self._client.channel,
                author=author,
                author_id=user_id,
                text=text,
                is_moderator=is_mod,
                is_broadcaster=is_broadcaster,
                raw_id=str(event.get("message_id", "")),
            )
            reply = self.on_chat(msg)
            return reply if (reply and self.allow_chat_replies) else None

        self._client._handle_event = unified_handle  # type: ignore[method-assign]

    async def run(self, stop_event: threading.Event) -> None:
        task = asyncio.create_task(self._client.run())
        try:
            while not stop_event.is_set() and not task.done():
                await asyncio.sleep(0.3)
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            elif task.exception() is not None:
                raise task.exception()  # type: ignore[misc]


class YouTubeLiveChatAdapter:
    """Official YouTube Data API v3 live chat reader with optional OAuth reply posting.

    - Read-only mode: needs only a YouTube Live URL / Video ID + `YOUTUBE_API_KEY`.
    - Read + Reply mode: also set `YOUTUBE_ACCESS_TOKEN` (OAuth token with
      `youtube.force-ssl` scope) so Rooki can write replies into the live chat!
    """

    API_BASE = "https://www.googleapis.com/youtube/v3"

    def __init__(
        self,
        video_url_or_id: str,
        api_key: str,
        *,
        access_token: str = "",
        on_chat: ChatCallback,
        on_status: StatusCallback = print,
        allow_chat_replies: bool = True,
        opener: Callable = urlopen,
    ) -> None:
        self.video_id = extract_youtube_video_id(video_url_or_id)
        self.api_key = api_key.strip()
        self.access_token = access_token.strip()
        if not self.api_key and not self.access_token:
            raise ValueError(
                "YouTube Live chat requires YOUTUBE_API_KEY (for reading) or YOUTUBE_ACCESS_TOKEN in .env."
            )
        self.on_chat = on_chat
        self.on_status = on_status
        self.allow_chat_replies = allow_chat_replies
        self._opener = opener
        self.live_chat_id = ""
        self._seen_ids: set[str] = set()

    def _request_json(self, method: str, path: str, params: dict[str, str], body: dict | None = None) -> dict:
        query = dict(params)
        headers: dict[str, str] = {"Accept": "application/json"}
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        elif self.api_key:
            query["key"] = self.api_key
        data = json.dumps(body).encode("utf-8") if body is not None else None
        if data is not None:
            headers["Content-Type"] = "application/json"
        url = f"{self.API_BASE}{path}?{urlencode(query)}"
        req = Request(url, data=data, method=method, headers=headers)
        try:
            with self._opener(req, timeout=20) as resp:
                raw = resp.read()
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"YouTube API HTTP {exc.code}: {detail[:240]}") from exc
        except URLError as exc:
            raise RuntimeError(f"Could not reach YouTube API: {exc.reason}") from exc
        return json.loads(raw.decode("utf-8")) if raw else {}

    def resolve_live_chat_id(self) -> str:
        payload = self._request_json(
            "GET", "/videos", {"part": "liveStreamingDetails,snippet", "id": self.video_id}
        )
        items = payload.get("items") or []
        if not items:
            raise RuntimeError(f"YouTube video {self.video_id!r} was not found.")
        details = items[0].get("liveStreamingDetails") or {}
        chat_id = str(details.get("activeLiveChatId", "")).strip()
        if not chat_id:
            raise RuntimeError(
                f"Video {self.video_id!r} does not have an active live chat right now."
            )
        self.live_chat_id = chat_id
        return chat_id

    def post_reply(self, text: str) -> None:
        if not self.access_token or not self.live_chat_id or not text:
            return
        self._request_json(
            "POST",
            "/liveChat/messages",
            {"part": "snippet"},
            {
                "snippet": {
                    "liveChatId": self.live_chat_id,
                    "type": "textMessageEvent",
                    "textMessageDetails": {"messageText": text[:200]},
                }
            },
        )

    def parse_messages(self, payload: dict) -> list[ChatMessage]:
        out: list[ChatMessage] = []
        for item in payload.get("items") or []:
            msg_id = str(item.get("id", ""))
            if msg_id and msg_id in self._seen_ids:
                continue
            if msg_id:
                self._seen_ids.add(msg_id)
            snippet = item.get("snippet") or {}
            text = str(snippet.get("displayMessage") or "").strip()
            if not text:
                continue
            author_info = item.get("authorDetails") or {}
            out.append(
                ChatMessage(
                    platform="youtube",
                    channel=self.video_id,
                    author=str(author_info.get("displayName") or "viewer"),
                    author_id=str(author_info.get("channelId") or ""),
                    text=text,
                    is_moderator=bool(author_info.get("isChatModerator") or author_info.get("isChatOwner")),
                    is_broadcaster=bool(author_info.get("isChatOwner")),
                    raw_id=msg_id,
                )
            )
        if len(self._seen_ids) > 2000:
            self._seen_ids = set(list(self._seen_ids)[-1000:])
        return out

    async def run(self, stop_event: threading.Event) -> None:
        self.on_status(f"Resolving YouTube Live chat for {self.video_id}…")
        await asyncio.to_thread(self.resolve_live_chat_id)
        mode_note = "read + reply" if (self.access_token and self.allow_chat_replies) else "read + voice"
        self.on_status(f"Connected to YouTube Live chat ({mode_note})")
        page_token: str | None = None
        first_poll = True
        while not stop_event.is_set():
            params = {"liveChatId": self.live_chat_id, "part": "snippet,authorDetails", "maxResults": "50"}
            if page_token:
                params["pageToken"] = page_token
            try:
                payload = await asyncio.to_thread(self._request_json, "GET", "/liveChat/messages", params)
                page_token = payload.get("nextPageToken") or page_token
                messages = self.parse_messages(payload)
                # Skip historical backlog on the very first poll so Rooki only reacts to live comments
                if not first_poll:
                    for msg in messages:
                        reply = self.on_chat(msg)
                        if reply and self.access_token and self.allow_chat_replies:
                            try:
                                await asyncio.to_thread(self.post_reply, reply)
                            except Exception as exc:
                                self.on_status(f"YouTube reply skipped: {exc}")
                first_poll = False
                wait_ms = max(2500, int(payload.get("pollingIntervalMillis", 4000)))
            except Exception as exc:
                self.on_status(f"YouTube chat error: {exc}")
                wait_ms = 6000
            end = time.monotonic() + (wait_ms / 1000.0)
            while not stop_event.is_set() and time.monotonic() < end:
                await asyncio.sleep(0.25)


def parse_kick_pusher_event(raw_packet: str, channel: str) -> ChatMessage | None:
    """Parse a Kick Pusher WebSocket `ChatMessageEvent` frame into a ChatMessage."""
    try:
        packet = json.loads(raw_packet)
    except json.JSONDecodeError:
        return None
    if not isinstance(packet, dict):
        return None
    event_name = str(packet.get("event", ""))
    if "ChatMessageEvent" not in event_name:
        return None
    data = packet.get("data")
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            return None
    if not isinstance(data, dict):
        return None
    text = str(data.get("content", "")).strip()
    if not text:
        return None
    sender = data.get("sender") or {}
    author = str(sender.get("username") or "viewer")
    author_id = str(sender.get("id") or author.casefold())
    identity = sender.get("identity") or {}
    badges = identity.get("badges") or []
    badge_types = {str((b or {}).get("type", "")).casefold() for b in badges}
    is_broadcaster = "broadcaster" in badge_types or author.casefold() == channel.casefold()
    is_mod = is_broadcaster or "moderator" in badge_types
    return ChatMessage(
        platform="kick",
        channel=channel.casefold(),
        author=author,
        author_id=author_id,
        text=text,
        is_moderator=is_mod,
        is_broadcaster=is_broadcaster,
        raw_id=str(data.get("id", "")),
    )


class KickChatAdapter:
    """Kick live chat reader over Kick's public Pusher WebSocket (zero API keys for reading).

    Optionally posts replies via Kick's official public API when `KICK_ACCESS_TOKEN`
    is set in `.env`.
    """

    PUSHER_URL = "wss://ws-us2.pusher.com/app/32cbd69e4b950bf97679?protocol=7&client=js&version=8.4.0&flash=false"

    def __init__(
        self,
        channel: str,
        *,
        chatroom_id: str = "",
        access_token: str = "",
        on_chat: ChatCallback,
        on_status: StatusCallback = print,
        allow_chat_replies: bool = True,
        opener: Callable = urlopen,
    ) -> None:
        clean = channel.strip().lstrip("@").casefold()
        if not clean:
            raise ValueError("Enter your Kick channel name (slug).")
        self.channel = clean
        self.chatroom_id = str(chatroom_id).strip()
        self.access_token = access_token.strip()
        self.on_chat = on_chat
        self.on_status = on_status
        self.allow_chat_replies = allow_chat_replies
        self._opener = opener
        self.broadcaster_user_id: int | None = None

    def resolve_chatroom_id(self) -> str:
        if self.chatroom_id:
            return self.chatroom_id
        req = Request(
            f"https://kick.com/api/v2/channels/{self.channel}",
            headers={"Accept": "application/json", "User-Agent": "Rooki-Chess-Streamer/2.0"},
        )
        try:
            with self._opener(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            raise RuntimeError(
                f"Could not look up Kick chatroom for {self.channel!r} ({exc}). "
                "You can also enter your numeric Kick Chatroom ID manually."
            ) from exc
        chatroom = data.get("chatroom") or {}
        cid = str(chatroom.get("id", "")).strip()
        if not cid:
            raise RuntimeError(f"Kick channel {self.channel!r} did not return a chatroom ID.")
        self.chatroom_id = cid
        if data.get("user_id") is not None:
            self.broadcaster_user_id = int(data["user_id"])
        return cid

    def post_reply(self, text: str) -> None:
        if not self.access_token or not text:
            return
        body: dict[str, Any] = {"content": text[:500], "type": "user"}
        if self.broadcaster_user_id is not None:
            body["broadcaster_user_id"] = self.broadcaster_user_id
        req = Request(
            "https://api.kick.com/public/v1/chat",
            data=json.dumps(body).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {self.access_token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        with self._opener(req, timeout=15):
            pass

    async def run(self, stop_event: threading.Event) -> None:
        try:
            from websockets.asyncio.client import connect
            from websockets.exceptions import ConnectionClosed
        except ImportError as exc:
            raise RuntimeError('Install WebSocket support with: pip install -e ".[twitch]"') from exc

        cid = await asyncio.to_thread(self.resolve_chatroom_id)
        while not stop_event.is_set():
            ws = None
            try:
                self.on_status(f"Connecting to Kick #{self.channel} (chatroom {cid})…")
                ws = await connect(self.PUSHER_URL, ping_interval=30, ping_timeout=30)
                await ws.send(
                    json.dumps({
                        "event": "pusher:subscribe",
                        "data": {"auth": "", "channel": f"chatrooms.{cid}.v2"},
                    })
                )
                self.on_status(f"Connected to Kick #{self.channel} (reading live comments)")
                while not stop_event.is_set():
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    except asyncio.TimeoutError:
                        continue
                    msg = parse_kick_pusher_event(str(raw), self.channel)
                    if msg is not None:
                        reply = self.on_chat(msg)
                        if reply and self.access_token and self.allow_chat_replies:
                            try:
                                await asyncio.to_thread(self.post_reply, reply)
                            except Exception as exc:
                                self.on_status(f"Kick reply skipped: {exc}")
            except ConnectionClosed:
                if not stop_event.is_set():
                    self.on_status("Kick chat disconnected; reconnecting in 4s…")
                    await asyncio.sleep(4)
            except Exception as exc:
                if not stop_event.is_set():
                    self.on_status(f"Kick chat error: {exc}")
                    await asyncio.sleep(5)
            finally:
                if ws is not None:
                    try:
                        await ws.close()
                    except Exception:
                        pass


class StreamChatManager:
    """Background thread manager hosting one active platform chat adapter cleanly."""

    def __init__(self, *, on_chat: ChatCallback, on_status: StatusCallback = print) -> None:
        self.on_chat = on_chat
        self.on_status = on_status
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.active_platform: str = ""
        self.last_status: str = "Disconnected"

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _report(self, text: str) -> None:
        self.last_status = text
        self.on_status(text)

    def start_twitch(
        self,
        channel: str,
        *,
        client_id: str = "",
        access_token: str = "",
        allow_chat_replies: bool = True,
    ) -> None:
        self.stop()
        cid = client_id.strip() or os.environ.get("TWITCH_CLIENT_ID", "").strip()
        tok = access_token.strip() or os.environ.get("TWITCH_ACCESS_TOKEN", "").strip()
        ch = channel.strip() or os.environ.get("TWITCH_CHANNEL", "").strip()
        if cid and tok:
            adapter: Any = TwitchEventSubAdapter(
                cid, tok, ch,
                on_chat=self.on_chat,
                on_status=self._report,
                allow_chat_replies=allow_chat_replies,
            )
            self.active_platform = "twitch (EventSub read+write)"
        else:
            adapter = TwitchReadOnlyIRCAdapter(
                ch,
                on_chat=self.on_chat,
                on_status=self._report,
            )
            self.active_platform = "twitch (zero-token read)"
        self._launch(adapter)

    def start_youtube(
        self,
        video_url_or_id: str,
        *,
        api_key: str = "",
        access_token: str = "",
        allow_chat_replies: bool = True,
    ) -> None:
        self.stop()
        key = api_key.strip() or os.environ.get("YOUTUBE_API_KEY", "").strip()
        tok = access_token.strip() or os.environ.get("YOUTUBE_ACCESS_TOKEN", "").strip()
        adapter = YouTubeLiveChatAdapter(
            video_url_or_id,
            key,
            access_token=tok,
            on_chat=self.on_chat,
            on_status=self._report,
            allow_chat_replies=allow_chat_replies,
        )
        self.active_platform = "youtube"
        self._launch(adapter)

    def start_kick(
        self,
        channel: str,
        *,
        chatroom_id: str = "",
        access_token: str = "",
        allow_chat_replies: bool = True,
    ) -> None:
        self.stop()
        tok = access_token.strip() or os.environ.get("KICK_ACCESS_TOKEN", "").strip()
        adapter = KickChatAdapter(
            channel,
            chatroom_id=chatroom_id,
            access_token=tok,
            on_chat=self.on_chat,
            on_status=self._report,
            allow_chat_replies=allow_chat_replies,
        )
        self.active_platform = "kick"
        self._launch(adapter)

    def _launch(self, adapter: Any) -> None:
        self._stop.clear()

        def worker() -> None:
            try:
                asyncio.run(adapter.run(self._stop))
            except Exception as exc:
                self._report(f"Chat stopped: {exc}")
            finally:
                if self._stop.is_set():
                    self._report("Disconnected")

        self._thread = threading.Thread(
            target=worker, name="rooki-stream-chat", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._thread = None
        self.active_platform = ""
