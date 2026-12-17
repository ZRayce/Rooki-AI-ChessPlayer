"""Automatic stream highlight & clip moment logger (100% local Markdown + JSON VOD markers).

Subscribes to verified chess & stream events on the EventBus (checkmates, brilliant forks,
blunders, puzzle completions, Evil Rooki takeovers, and manual `!rooki clip` bookmarks) and
records clean elapsed-time VOD markers under `data/highlights/`.
"""
from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import threading
import time
from typing import Any

from .core.event_bus import EventBus, EventKind, RookiEvent


def format_elapsed(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hrs, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    return f"{hrs:02d}:{mins:02d}:{secs:02d}"


@dataclass(frozen=True)
class HighlightMoment:
    elapsed_seconds: float
    elapsed_str: str
    recorded_at: str
    kind: str
    title: str
    san: str = ""
    fen: str = ""
    note: str = ""
    triggered_by: str = "auto"

    def to_markdown_line(self) -> str:
        san_part = f" (`{self.san}`)" if self.san else ""
        note_part = f" — {self.note}" if self.note else ""
        return f"- **`[{self.elapsed_str}]`** **{self.kind.upper()}**{san_part}: {self.title}{note_part} *(by {self.triggered_by})*"


class HighlightLogger:
    """Thread-safe local VOD highlight bookmark logger for chess streamers."""

    def __init__(
        self,
        *,
        output_dir: str | Path = "data/highlights",
        session_name: str | None = None,
        max_recent: int = 50,
    ) -> None:
        self._lock = threading.Lock()
        self.output_dir = Path(output_dir)
        self._started_at = time.monotonic()
        stamp = session_name or datetime.now(timezone.utc).strftime("session_%Y%m%d_%H%M%S")
        self.md_path = self.output_dir / f"{stamp}.md"
        self.json_path = self.output_dir / f"{stamp}.json"
        self._moments: deque[HighlightMoment] = deque(maxlen=max(10, int(max_recent)))
        self._last_sig: tuple[str, str] | None = None
        self._last_ts: float = -1e9
        self._unsubscribers: list[Any] = []

    def attach(self, bus: EventBus) -> None:
        for kind in (
            EventKind.CHECKMATE_DETECTED,
            EventKind.TACTIC_DETECTED,
            EventKind.BLUNDER_DETECTED,
            EventKind.PUZZLE_COMPLETED,
            EventKind.PERSONALITY_MODE_CHANGED,
        ):
            self._unsubscribers.append(bus.subscribe(kind, self._on_event))

    def detach(self) -> None:
        for unsub in self._unsubscribers:
            try:
                unsub()
            except Exception:
                pass
        self._unsubscribers.clear()

    def _on_event(self, event: RookiEvent) -> None:
        p = event.payload or {}
        if event.kind == EventKind.CHECKMATE_DETECTED:
            if not bool(p.get("verified", True)):
                return
            san = str(p.get("san", ""))
            who = "Rooki victory!" if p.get("rooki_won") else "Checkmate on the board!"
            self.record("checkmate", who, san=san, triggered_by="auto")
        elif event.kind == EventKind.TACTIC_DETECTED:
            if bool(p.get("verified", True)) and bool(p.get("brilliant", False)):
                tactics = ", ".join(str(t) for t in (p.get("tactics") or ())) or "brilliant tactic"
                self.record("tactic", f"Big tactic spotted ({tactics})", san=str(p.get("san", "")), triggered_by="auto")
        elif event.kind == EventKind.BLUNDER_DETECTED:
            if bool(p.get("verified", True)):
                self.record("blunder", "Dramatic blunder on the board!", san=str(p.get("san", "")), triggered_by="auto")
        elif event.kind == EventKind.PUZZLE_COMPLETED:
            self.record("puzzle", f"Solved tactical puzzle: {p.get('title', 'Puzzle')}", triggered_by="auto")
        elif event.kind == EventKind.PERSONALITY_MODE_CHANGED:
            if str(p.get("profile", "")).lower() == "evil":
                self.record("evil_mode", "Evil Rooki took over the stream!", triggered_by="auto")

    def record(
        self,
        kind: str,
        title: str,
        *,
        san: str = "",
        fen: str = "",
        note: str = "",
        triggered_by: str = "manual",
        now: float | None = None,
    ) -> HighlightMoment | None:
        ts = time.monotonic() if now is None else float(now)
        clean_kind = str(kind or "clip").strip().lower()[:24]
        clean_title = " ".join(str(title or "Highlight moment").split()).strip()[:160]
        clean_san = str(san or "").strip()[:16]
        sig = (clean_kind, clean_san or clean_title)

        with self._lock:
            if sig == self._last_sig and (ts - self._last_ts) < 3.0 and triggered_by == "auto":
                return None
            self._last_sig = sig
            self._last_ts = ts
            elapsed = max(0.0, ts - self._started_at)
            moment = HighlightMoment(
                elapsed_seconds=round(elapsed, 2),
                elapsed_str=format_elapsed(elapsed),
                recorded_at=datetime.now(timezone.utc).isoformat(),
                kind=clean_kind,
                title=clean_title,
                san=clean_san,
                fen=str(fen or "")[:100],
                note=" ".join(str(note or "").split()).strip()[:200],
                triggered_by=str(triggered_by or "manual")[:32],
            )
            self._moments.append(moment)
            self._persist_locked(moment)
            return moment

    def _persist_locked(self, moment: HighlightMoment) -> None:
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            is_new = not self.md_path.exists()
            with self.md_path.open("a", encoding="utf-8") as fh:
                if is_new:
                    fh.write(f"# Rooki Stream Highlights ({self.md_path.stem})\n\n")
                fh.write(moment.to_markdown_line() + "\n")
            data = [asdict(m) for m in self._moments]
            self.json_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        except OSError:
            pass

    def recent(self, limit: int = 20) -> list[HighlightMoment]:
        with self._lock:
            items = list(self._moments)
        return items[-max(1, int(limit)) :]

    @property
    def count(self) -> int:
        with self._lock:
            return len(self._moments)
