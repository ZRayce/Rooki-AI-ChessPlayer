"""Independent emergency-stop mechanism decoupled from chess and vision loops."""
from __future__ import annotations

from datetime import datetime, timezone
import threading
from typing import Callable

from ..core.event_bus import EventBus, EventKind


class EmergencyStopController:
    """Thread-safe emergency stop that immediately halts pending actions.

    Works independently of Stockfish, vision, and TTS. Listeners registered via
    `add_listener()` are invoked synchronously when `trigger()` is called so
    mouse automation and speech can be halted immediately.
    """

    def __init__(self, *, event_bus: EventBus | None = None) -> None:
        self._lock = threading.RLock()
        self._triggered = threading.Event()
        self._reason: str = ""
        self._source: str = ""
        self._triggered_at: str | None = None
        self._listeners: list[Callable[[str, str], None]] = []
        self._hotkey_handle: object | None = None
        self._bus = event_bus

    @property
    def is_triggered(self) -> bool:
        return self._triggered.is_set()

    @property
    def reason(self) -> str:
        with self._lock:
            return self._reason

    @property
    def source(self) -> str:
        with self._lock:
            return self._source

    @property
    def triggered_at(self) -> str | None:
        with self._lock:
            return self._triggered_at

    def add_listener(self, callback: Callable[[str, str], None]) -> Callable[[], None]:
        """Register a callback(reason, source) fired immediately on emergency stop."""
        with self._lock:
            self._listeners.append(callback)

        def remove() -> None:
            with self._lock:
                if callback in self._listeners:
                    self._listeners.remove(callback)

        return remove

    def trigger(self, reason: str = "Operator requested emergency stop", *, source: str = "operator") -> None:
        with self._lock:
            self._reason = str(reason).strip() or "Emergency stop triggered"
            self._source = str(source).strip() or "unknown"
            self._triggered_at = datetime.now(timezone.utc).isoformat()
            self._triggered.set()
            callbacks = list(self._listeners)
        if self._bus is not None:
            self._bus.emit(
                EventKind.EMERGENCY_STOP_REQUESTED,
                self._source,
                {"reason": self._reason},
            )
        for callback in callbacks:
            try:
                callback(self._reason, self._source)
            except Exception:
                pass

    def reset(self) -> None:
        """Explicitly clear the emergency-stop latch (caller must keep app paused)."""
        with self._lock:
            self._triggered.clear()
            self._reason = ""
            self._source = ""
            self._triggered_at = None

    def bind_global_hotkey(self, hotkey: str = "ctrl+shift+escape") -> bool:
        """Bind an optional global emergency-stop hotkey if `keyboard` is available."""
        self.unbind_global_hotkey()
        try:
            import keyboard

            self._hotkey_handle = keyboard.add_hotkey(
                hotkey,
                lambda: self.trigger(f"Global hotkey {hotkey} pressed", source="hotkey"),
                suppress=False,
            )
            return True
        except Exception:
            self._hotkey_handle = None
            return False

    def unbind_global_hotkey(self) -> None:
        handle = self._hotkey_handle
        self._hotkey_handle = None
        if handle is None:
            return
        try:
            import keyboard

            keyboard.remove_hotkey(handle)
        except Exception:
            pass
