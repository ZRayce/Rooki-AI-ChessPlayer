"""Small always-on-top controls for the Rooki screen companion.

Tk owns its own UI thread. The vision loop polls a thread-safe command queue,
so OpenCV and capture state are only changed by the vision thread.
"""
from __future__ import annotations

from queue import Empty, Queue
import threading


class FloatingControls:
    """A compact Windows-friendly companion panel with thread-safe commands."""

    VALID_COMMANDS = frozenset({"start", "pause", "resume", "toggle_preview", "flip", "stop", "close"})

    def __init__(self) -> None:
        self._commands: Queue[str] = Queue()
        self._status_lock = threading.Lock()
        self._status = "Starting capture…"
        self._ready_to_start = False
        self._live = {
            "board": "Waiting for board recognition",
            "detected": "—",
            "rooki": "—",
            "commentary": "Rooki is watching the board.",
            "voice": "Voice: disabled",
            "history": "No moves yet",
        }
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._closed = threading.Event()
        self._shutdown = threading.Event()
        self.error: BaseException | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, name="rooki-floating-controls", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(timeout=5):
            raise RuntimeError("Rooki floating controls did not initialize in time.")
        if self.error is not None:
            raise RuntimeError(f"Could not start Rooki floating controls: {self.error}") from self.error

    def set_status(self, status: str) -> None:
        with self._status_lock:
            self._status = str(status)[:100]

    def set_ready(self, ready: bool) -> None:
        with self._status_lock:
            self._ready_to_start = bool(ready)

    def set_live_data(self, **values: str) -> None:
        """Publish live game/voice information from the vision thread."""
        allowed = set(self._live)
        with self._status_lock:
            for key, value in values.items():
                if key in allowed:
                    self._live[key] = str(value)[:240]

    def drain_commands(self) -> list[str]:
        commands: list[str] = []
        while True:
            try:
                commands.append(self._commands.get_nowait())
            except Empty:
                return commands

    def stop(self) -> None:
        if self._thread is None or self._closed.is_set():
            return
        self._shutdown.set()
        # Let the Tk-owning thread destroy its root and finish mainloop before
        # interpreter teardown; a timed-out daemon can trigger Tcl_AsyncDelete.
        self._thread.join()

    def _run(self) -> None:
        try:
            import tkinter as tk

            root = tk.Tk()
            root.title("Rooki")
            root.geometry("370x440+24+90")
            root.resizable(False, False)
            root.attributes("-topmost", True)
            root.configure(bg="#171b22")
            root.protocol("WM_DELETE_WINDOW", lambda: self._commands.put("stop"))

            title = tk.Label(
                root, text="♟  ROOKI", bg="#171b22", fg="#f3f5f7",
                font=("Segoe UI", 12, "bold"), anchor="w",
            )
            title.pack(fill="x", padx=12, pady=(9, 2))
            status = tk.Label(
                root, text="Starting capture…", bg="#171b22", fg="#aeb8c5",
                font=("Segoe UI", 9), anchor="w", justify="left", wraplength=280,
            )
            status.pack(fill="x", padx=12, pady=(0, 8))

            details = tk.Frame(root, bg="#202630", padx=10, pady=8)
            details.pack(fill="both", expand=True, padx=10, pady=(0, 8))
            fields: dict[str, object] = {}
            for key, heading in (
                ("board", "BOARD"), ("detected", "LAST DETECTED MOVE"),
                ("rooki", "ROOKI'S MOVE"), ("commentary", "ROOKI SAYS"),
                ("voice", "MICROPHONE"), ("history", "MOVE HISTORY"),
            ):
                tk.Label(details, text=heading, bg="#202630", fg="#7fd7ad",
                         font=("Segoe UI", 8, "bold"), anchor="w").pack(fill="x")
                value = tk.Label(details, text=self._live[key], bg="#202630", fg="#f3f5f7",
                                 font=("Segoe UI", 9), anchor="w", justify="left",
                                 wraplength=330)
                value.pack(fill="x", pady=(0, 5))
                fields[key] = value

            buttons = tk.Frame(root, bg="#171b22")
            buttons.pack(fill="x", padx=8, pady=2)

            def add_button(label: str, command: str) -> None:
                tk.Button(
                    buttons, text=label, command=lambda: self._commands.put(command),
                    bg="#303947", fg="#ffffff", activebackground="#46566b",
                    activeforeground="#ffffff", relief="flat", bd=0,
                    font=("Segoe UI", 9), padx=8, pady=6,
                ).pack(side="left", expand=True, fill="x", padx=3)

            start_button = tk.Button(
                root, text="Start Game", command=lambda: self._commands.put("start"),
                bg="#176b45", fg="#ffffff", activebackground="#21865a",
                activeforeground="#ffffff", relief="flat", bd=0,
                font=("Segoe UI", 10, "bold"), padx=10, pady=7, state="disabled",
            )
            start_button.pack(fill="x", padx=11, pady=(0, 6))

            add_button("Pause", "pause")
            add_button("Resume", "resume")
            add_button("Preview", "toggle_preview")
            add_button("Flip", "flip")
            add_button("Stop", "stop")
            self._ready.set()

            def refresh() -> None:
                if self._shutdown.is_set():
                    root.destroy()
                    return
                if self._closed.is_set():
                    return
                with self._status_lock:
                    current = self._status
                    ready = self._ready_to_start
                    live = dict(self._live)
                status.configure(text=current)
                for key, value in live.items():
                    fields[key].configure(text=value)
                start_button.configure(state=("normal" if ready else "disabled"))
                root.after(250, refresh)

            root.after(100, refresh)
            root.mainloop()
        except BaseException as exc:
            self.error = exc
            self._ready.set()
        finally:
            self._closed.set()
