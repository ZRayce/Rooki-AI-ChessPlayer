"""Offline end-to-end smoke test for Rooki's chess-to-OBS pipeline.

Run with: python -m rooki.stream_smoke
This starts only a loopback HTTP server and never connects to Twitch or a chess site.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
from urllib.request import ProxyHandler, build_opener

import chess

from .autonomous import AutonomousPlayer
from .personality import RookiPersonality
from .recovery import SessionCheckpoint
from .stream_overlay import OverlayState, create_overlay_server


def _open_loopback(url: str, *, timeout: float = 3.0):
    """Bypass system HTTP proxies when talking to 127.0.0.1 loopback servers."""
    opener = build_opener(ProxyHandler({}))
    return opener.open(url, timeout=timeout)


def run_smoke() -> dict[str, str]:
    results: dict[str, str] = {}
    board = chess.Board()
    player = AutonomousPlayer()
    plan = player.plan_move(board, chess.WHITE)
    move = chess.Move.from_uci(plan.uci)
    if move not in board.legal_moves:
        raise RuntimeError("Chess brain returned an illegal move.")
    results["chess"] = f"PASS ({plan.san}, {player.brain.nodes} search nodes)"

    personality = RookiPersonality(seed=1)
    line = personality.own_move(board, move)
    overlay_state = OverlayState()
    overlay_state.update(
        status="Practice",
        message=line,
        mood=personality.mood,
        emotion=personality.emotion.value,
        rooki_move=plan.san,
    )
    server = create_overlay_server(overlay_state, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        with _open_loopback(f"http://127.0.0.1:{port}/state", timeout=3) as response:
            state = json.loads(response.read().decode("utf-8"))
        if state["message"] != line or state["mood"] != personality.mood:
            raise RuntimeError("OBS overlay did not receive the personality update.")
        with _open_loopback(f"http://127.0.0.1:{port}/overlay", timeout=3) as response:
            html = response.read().decode("utf-8")
        if "ROOKI.exe" not in html:
            raise RuntimeError("OBS overlay page did not load.")
        with _open_loopback(f"http://127.0.0.1:{port}/avatar", timeout=3) as response:
            avatar_html = response.read().decode("utf-8")
        if "rookiSvg" not in avatar_html:
            raise RuntimeError("OBS avatar page did not load.")
        results["personality + OBS"] = "PASS (dialogue, emotion, and SVG avatar reached local overlay)"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

    board.push(move)
    with tempfile.TemporaryDirectory() as folder:
        checkpoint = Path(folder) / "session.json"
        SessionCheckpoint.save(checkpoint, board, {"mode": "smoke-test"})
        restored = SessionCheckpoint.load(checkpoint)
    if restored.board.fen() != board.fen():
        raise RuntimeError("Session checkpoint did not restore the chess position.")
    results["crash recovery"] = "PASS (legal history saved and restored)"

    results["voice"] = (
        "AVAILABLE" if importlib.util.find_spec("pyttsx3") else "OPTIONAL (install [voice])"
    )
    results["Twitch"] = (
        "CONFIGURED (not contacted)" if all(
            os.environ.get(key)
            for key in ("TWITCH_CLIENT_ID", "TWITCH_ACCESS_TOKEN", "TWITCH_CHANNEL")
        ) else "OPTIONAL (credentials not configured; not contacted)"
    )
    return results


def main() -> None:
    print("ROOKI OFFLINE STREAM SMOKE TEST")
    print("=" * 34)
    results = run_smoke()
    for component, status in results.items():
        print(f"{component:20} {status}")
    print("\nNo external accounts or chess websites were contacted.")


if __name__ == "__main__":
    main()
