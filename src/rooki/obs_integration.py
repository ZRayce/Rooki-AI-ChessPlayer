"""Optional OBS WebSocket v5 adapter for scene and caption-source automation.

Rooki works completely standalone without OBS. When enabled, this module
connects to the local OBS WebSocket server (default ws://127.0.0.1:4455) using
the standard OBS WebSocket v5 SHA-256 authentication handshake.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import uuid
from typing import Any


def compute_obs_auth(password: str, salt: str, challenge: str) -> str:
    """Compute the OBS WebSocket v5 authentication response string."""
    secret = base64.b64encode(
        hashlib.sha256((password + salt).encode("utf-8")).digest()
    ).decode("ascii")
    return base64.b64encode(
        hashlib.sha256((secret + challenge).encode("utf-8")).digest()
    ).decode("ascii")


class OBSWebSocketAdapter:
    """Minimal async OBS WebSocket v5 client for optional stream scene control."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 4455,
        password: str | None = None,
    ) -> None:
        self.host = host.strip() or "127.0.0.1"
        self.port = int(port)
        self._password = (
            password if password is not None else os.environ.get("OBS_WS_PASSWORD", "")
        )
        self._ws = None
        self.connected = False

    @property
    def url(self) -> str:
        return f"ws://{self.host}:{self.port}"

    async def connect(self) -> None:
        try:
            from websockets.asyncio.client import connect as ws_connect
        except ImportError as exc:
            raise RuntimeError('Install WebSocket support with: pip install -e ".[twitch]"') from exc

        self._ws = await ws_connect(self.url, open_timeout=5)
        hello = json.loads(await self._ws.recv())
        if hello.get("op") != 0:
            await self.close()
            raise RuntimeError("OBS WebSocket did not send Hello (op=0).")

        identify_data: dict[str, Any] = {"rpcVersion": 1}
        auth = (hello.get("d") or {}).get("authentication")
        if auth:
            if not self._password:
                await self.close()
                raise RuntimeError("OBS WebSocket requires OBS_WS_PASSWORD in .env.")
            identify_data["authentication"] = compute_obs_auth(
                self._password, str(auth["salt"]), str(auth["challenge"])
            )

        await self._ws.send(json.dumps({"op": 1, "d": identify_data}))
        identified = json.loads(await self._ws.recv())
        if identified.get("op") != 2:
            await self.close()
            raise RuntimeError("OBS WebSocket authentication failed.")
        self.connected = True

    async def call(self, request_type: str, request_data: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.connected or self._ws is None:
            raise RuntimeError("Not connected to OBS WebSocket.")
        req_id = uuid.uuid4().hex
        payload = {
            "op": 6,
            "d": {
                "requestType": request_type,
                "requestId": req_id,
                "requestData": request_data or {},
            },
        }
        await self._ws.send(json.dumps(payload))
        while True:
            raw = await self._ws.recv()
            msg = json.loads(raw)
            if msg.get("op") == 7 and (msg.get("d") or {}).get("requestId") == req_id:
                return dict(msg["d"])

    async def set_current_scene(self, scene_name: str) -> dict[str, Any]:
        return await self.call("SetCurrentProgramScene", {"sceneName": scene_name})

    async def set_text_source(self, source_name: str, text: str) -> dict[str, Any]:
        return await self.call(
            "SetInputSettings",
            {"inputName": source_name, "inputSettings": {"text": str(text)[:400]}},
        )

    async def close(self) -> None:
        self.connected = False
        ws = self._ws
        self._ws = None
        if ws is not None:
            try:
                await ws.close()
            except Exception:
                pass
