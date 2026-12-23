"""Tests for automatic VOD highlight/clip logger and interactive streamer chat commands."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

import chess

from rooki.chat_responder import LiveGameContext, StreamChatResponder
from rooki.core.event_bus import EventBus, EventKind, RookiEvent
from rooki.highlights import HighlightLogger, format_elapsed
from rooki.memory import RookiMemory
from rooki.personality import RookiPersonality
from rooki.personality_profiles import ProfileManager
from rooki.stream_chat import ChatMessage


class HighlightsAndChatEngagementTests(unittest.TestCase):
    def test_highlight_logger_captures_bus_events_and_writes_md_and_json(self) -> None:
        self.assertEqual(format_elapsed(125), "00:02:05")
        with tempfile.TemporaryDirectory() as td:
            bus = EventBus()
            hl = HighlightLogger(output_dir=Path(td), session_name="test_stream")
            hl.attach(bus)
            try:
                bus.publish(
                    RookiEvent(
                        EventKind.CHECKMATE_DETECTED,
                        "test",
                        payload={"verified": True, "rooki_won": True, "san": "Qh7#"},
                    )
                )
                bus.publish(
                    RookiEvent(
                        EventKind.TACTIC_DETECTED,
                        "test",
                        payload={"verified": True, "brilliant": True, "san": "Nxc7+", "tactics": ["fork"]},
                    )
                )
                bus.publish(
                    RookiEvent(EventKind.PUZZLE_COMPLETED, "test", payload={"title": "Back-Rank Mate"})
                )
                self.assertEqual(hl.count, 3)
                self.assertTrue(hl.md_path.is_file())
                self.assertTrue(hl.json_path.is_file())
                md = hl.md_path.read_text(encoding="utf-8")
                self.assertIn("Qh7#", md)
                self.assertIn("Nxc7+", md)
                self.assertIn("Back-Rank Mate", md)
                parsed = json.loads(hl.json_path.read_text(encoding="utf-8"))
                self.assertEqual(len(parsed), 3)
            finally:
                hl.detach()

    def test_interactive_chat_commands_clip_stats_hint_hype_roast_and_mod_evil(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mem = RookiMemory(path=Path(td) / "mem.sqlite3")
            mem.record_puzzle_solved(streak=1)
            hl = HighlightLogger(output_dir=Path(td) / "hl", session_name="chat_test")
            pers = RookiPersonality(seed=4, memory=mem)
            pm = ProfileManager(personality=pers)
            # Position with a hanging Black knight on d5
            board = chess.Board("4k3/8/8/3n4/8/8/3R4/4K3 w - - 0 1")
            responder = StreamChatResponder(
                personality=pers,
                memory=mem,
                highlights=hl,
                profile_manager=pm,
                get_context=lambda: LiveGameContext(board=board, last_move_san="Rd2"),
            )

            # !rooki clip records VOD bookmark
            d_clip = responder.handle_message(
                ChatMessage(platform="twitch", channel="#rooki", author="Alex", author_id="a1", text="!rooki clip"),
                now=10.0,
            )
            self.assertTrue(d_clip.should_reply)
            self.assertIn("Highlight bookmarked", d_clip.reply_text)
            self.assertEqual(hl.count, 1)

            # !rooki stats reports Level/XP/puzzles
            d_stats = responder.handle_message(
                ChatMessage(platform="twitch", channel="#rooki", author="Sam", author_id="s1", text="!rooki stats"),
                now=20.0,
            )
            self.assertIn("Lv.", d_stats.reply_text)
            self.assertIn("1 puzzles solved", d_stats.reply_text)

            # !rooki hint spots loose piece on d5
            d_hint = responder.handle_message(
                ChatMessage(platform="twitch", channel="#rooki", author="Mia", author_id="m1", text="!rooki hint"),
                now=30.0,
            )
            self.assertIn("d5", d_hint.reply_text)

            # !rooki hype & !rooki roast
            d_hype = responder.handle_message(
                ChatMessage(platform="twitch", channel="#rooki", author="Leo", author_id="l1", text="!rooki hype"),
                now=40.0,
            )
            self.assertTrue(d_hype.should_reply)
            d_roast = responder.handle_message(
                ChatMessage(platform="twitch", channel="#rooki", author="Kai", author_id="k1", text="!rooki roast"),
                now=50.0,
            )
            self.assertTrue(d_roast.should_reply)

            # Non-moderator CANNOT activate !rooki evil
            d_denied = responder.handle_message(
                ChatMessage(platform="twitch", channel="#rooki", author="Viewer", author_id="v1", text="!rooki evil", is_moderator=False),
                now=60.0,
            )
            self.assertIn("Only the broadcaster or a moderator", d_denied.reply_text)
            self.assertFalse(pm.is_evil)

            # Moderator CAN activate !rooki evil and switch back with !rooki normal
            d_evil = responder.handle_message(
                ChatMessage(platform="twitch", channel="#rooki", author="Mod", author_id="mod1", text="!rooki evil", is_moderator=True),
                now=65.0,
            )
            self.assertEqual(d_evil.command_action, "evil")
            self.assertTrue(pm.is_evil)

            d_norm = responder.handle_message(
                ChatMessage(platform="twitch", channel="#rooki", author="Mod", author_id="mod1", text="!rooki normal", is_moderator=True),
                now=70.0,
            )
            self.assertEqual(d_norm.command_action, "normal")
            self.assertFalse(pm.is_evil)


if __name__ == "__main__":
    unittest.main()
