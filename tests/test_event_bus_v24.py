"""Milestone 1 tests: typed RookiEvent, bounded priority EventBus, expiry, dedupe, coalescing, metrics."""
from __future__ import annotations

import threading
import time
import unittest

from rooki.core.event_bus import EventBus, EventKind, EventPriority, RookiEvent


class EventBusV24Tests(unittest.TestCase):
    def test_subscribe_unsubscribe_and_handler_exception_isolation(self):
        bus = EventBus()
        seen: list[str] = []

        def broken(_ev: RookiEvent) -> None:
            raise RuntimeError("boom")

        def healthy(ev: RookiEvent) -> None:
            seen.append(ev.kind.value)

        unsub = bus.subscribe(EventKind.MOVE_VERIFIED, broken)
        bus.subscribe(EventKind.MOVE_VERIFIED, healthy)
        bus.emit(EventKind.MOVE_VERIFIED, "vision", {"san": "e4"})
        self.assertEqual(seen, ["move.verified"])
        self.assertEqual(len(bus.handler_errors), 1)
        self.assertEqual(bus.metrics()["handler_errors"], 1)

        unsub()
        bus.emit(EventKind.MOVE_VERIFIED, "vision", {"san": "e5"})
        self.assertEqual(len(seen), 2)
        self.assertEqual(len(bus.handler_errors), 1)

    def test_expiry_deduplication_and_secret_redaction(self):
        bus = EventBus(dedupe_window_seconds=2.0)
        received: list[RookiEvent] = []
        bus.subscribe(None, received.append)

        # Already expired event is dropped
        expired = RookiEvent(
            kind=EventKind.STREAM_AMBIENT_PROMPT_REQUESTED,
            source="director",
            expires_at=time.monotonic() - 1.0,
        )
        bus.publish(expired)
        self.assertEqual(len(received), 0)
        self.assertEqual(bus.metrics()["dropped_expired"], 1)

        # Dedupe suppresses identical key within window
        bus.emit(EventKind.BOARD_LOCATED, "vision", {"x": 1}, dedupe_key="board:1")
        bus.emit(EventKind.BOARD_LOCATED, "vision", {"x": 1}, dedupe_key="board:1")
        self.assertEqual(len(received), 1)
        self.assertEqual(bus.metrics()["deduplicated"], 1)

        # Secrets and raw bytes are redacted in safe export
        ev = bus.emit(
            EventKind.CHAT_MESSAGE_SELECTED,
            "chat",
            {"api_key": "sk-secret1234567890", "raw_audio": b"\x00\x01\x02", "note": "Bearer abcdefgh123"},
        )
        safe = ev.to_safe_dict()
        self.assertEqual(safe["payload"]["api_key"], "[REDACTED]")
        self.assertEqual(safe["payload"]["raw_audio"], "[REDACTED]")
        self.assertIn("[REDACTED]", safe["payload"]["note"])

    def test_async_priority_coalescing_bounded_overflow_and_clean_shutdown(self):
        gate = threading.Event()
        order: list[str] = []
        done = threading.Event()

        def handler(ev: RookiEvent) -> None:
            if ev.payload.get("block"):
                gate.wait(timeout=2.0)
            order.append(ev.payload.get("tag", ev.kind.value))
            if ev.payload.get("last"):
                done.set()

        bus = EventBus(async_dispatch=True, max_queue_size=8)
        bus.subscribe(None, handler)
        try:
            # First event holds worker briefly so subsequent events queue up
            bus.emit(EventKind.STATE_CHANGED, "test", {"block": True, "tag": "first"})
            time.sleep(0.05)

            # High-frequency RMS frames coalesce to latest value
            for i in range(5):
                bus.emit(
                    EventKind.TTS_AUDIO_FRAME,
                    "voice",
                    {"tag": f"rms:{i}", "rms": i / 5.0},
                    priority=EventPriority.LOW,
                    coalesce_key="tts_rms",
                )

            # Fill queue with low-priority items, then inject CRITICAL emergency stop
            for j in range(10):
                bus.emit(
                    EventKind.STREAM_AMBIENT_PROMPT_REQUESTED,
                    "director",
                    {"tag": f"low:{j}"},
                    priority=EventPriority.LOW,
                )
            bus.emit(
                EventKind.EMERGENCY_STOP_REQUESTED,
                "safety",
                {"tag": "CRITICAL_ESTOP"},
                priority=EventPriority.CRITICAL,
            )
            bus.emit(
                EventKind.MOVE_VERIFIED,
                "vision",
                {"tag": "normal_move", "last": True},
                priority=EventPriority.NORMAL,
            )

            gate.set()
            self.assertTrue(done.wait(timeout=3.0))
        finally:
            bus.shutdown(drain=True, timeout=2.0)

        # CRITICAL must run immediately after the in-flight first event, before normal & low
        self.assertEqual(order[0], "first")
        self.assertEqual(order[1], "CRITICAL_ESTOP")
        self.assertEqual(order[2], "normal_move")
        metrics = bus.metrics()
        self.assertGreaterEqual(metrics["coalesced"], 1)
        self.assertGreaterEqual(metrics["dropped_full"], 1)


if __name__ == "__main__":
    unittest.main()
