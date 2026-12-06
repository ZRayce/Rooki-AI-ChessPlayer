"""Offline wake-word, push-to-talk and local Windows speech output for Rooki."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import queue
import re
import threading
from typing import Callable, Iterable


@dataclass(frozen=True)
class VoiceCommand:
    name: str
    value: str | None = None
    transcript: str = ""


def parse_command(transcript: str) -> VoiceCommand | None:
    """Turn a recognized sentence into a small, explicit game-control command.

    Negated or contradictory control phrases are ignored rather than guessed.
    """
    text = re.sub(r"[^a-z0-9' ]+", " ", transcript.casefold())
    text = " ".join(text.split())
    if not text:
        return None

    if re.search(r"\b(?:don't|do not|never|no need to)\s+(?:pause|stop|resume|continue)\b", text):
        return None

    pause = re.search(r"\b(pause|stop moving|hold on|wait a second)\b", text)
    resume = re.search(r"\b(resume|continue|unpause|go ahead)\b", text)
    if pause and resume:
        return None
    if pause:
        return VoiceCommand("pause", transcript=transcript)
    if resume:
        return VoiceCommand("resume", transcript=transcript)

    if re.search(r"\b(status|how are you|whose turn|what is happening)\b", text):
        return VoiceCommand("status", transcript=transcript)
    if re.search(r"\b(help|what can you do)\b", text):
        return VoiceCommand("help", transcript=transcript)

    match = re.search(r"\b(?:you're|you are|play as|be)\s+(white|black)\b", text)
    if match:
        return VoiceCommand("set_color", match.group(1), transcript)
    match = re.search(r"\b(?:i'm|i am)\s+(white|black)\b", text)
    if match:
        human_color = match.group(1)
        rooki_color = "black" if human_color == "white" else "white"
        return VoiceCommand("set_color", rooki_color, transcript)
    return None


_FEMALE_VOICE_HINTS = (
    "zira", "aria", "jenny", "hazel", "samantha", "victoria",
    "female", "woman", "eva", "susan", "karen",
)


def choose_streamer_voice(voices: Iterable[object], preferred: str | None = None):
    """Choose an installed feminine-sounding system voice without cloud services.

    An explicit ROOKI_TTS_VOICE substring takes priority. Otherwise prefer common
    feminine Windows/SAPI voices, then fall back to the system default.
    """
    available = list(voices)
    if preferred:
        wanted = preferred.casefold()
        for voice in available:
            identity = f"{getattr(voice, 'id', '')} {getattr(voice, 'name', '')}".casefold()
            if wanted in identity:
                return voice

    for hint in _FEMALE_VOICE_HINTS:
        for voice in available:
            identity = f"{getattr(voice, 'id', '')} {getattr(voice, 'name', '')}".casefold()
            if hint in identity:
                return voice
    return available[0] if available else None


class SpeechOutput:
    """Thread-safe, fully local TTS using an installed Windows/system voice."""

    def __init__(self, rate: int | None = None, volume: float | None = None,
                 voice: str | None = None) -> None:
        try:
            import pyttsx3
        except ImportError as exc:
            raise RuntimeError('Install voice support with: pip install -e ".[voice]"') from exc

        # A lively but still understandable streamer pace; all settings are local.
        self.rate = int(rate if rate is not None else os.getenv("ROOKI_TTS_RATE", "188"))
        self.volume = max(0.0, min(1.0, float(
            volume if volume is not None else os.getenv("ROOKI_TTS_VOLUME", "0.95")
        )))
        preferred = voice if voice is not None else os.getenv("ROOKI_TTS_VOICE", "").strip()
        self._queue: queue.Queue[tuple[str, str] | None] = queue.Queue()
        self._ready = threading.Event()
        self._error: Exception | None = None
        self._closed = False
        self._thread = threading.Thread(
            target=self._worker, args=(pyttsx3, preferred), daemon=True
        )
        self._thread.start()
        if not self._ready.wait(timeout=10):
            raise RuntimeError("The local speech engine did not initialize in time.")
        if self._error is not None:
            raise RuntimeError(f"Could not initialize local speech: {self._error}") from self._error

    def _worker(self, pyttsx3, preferred: str) -> None:
        try:
            engine = pyttsx3.init()
            engine.setProperty("rate", self.rate)
            engine.setProperty("volume", self.volume)
            selected = choose_streamer_voice(engine.getProperty("voices") or [], preferred)
            if selected is not None:
                engine.setProperty("voice", selected.id)
            self.voice_name = getattr(selected, "name", "system default")
            self._ready.set()
            while True:
                item = self._queue.get()
                if item is None:
                    break
                text, mood = item
                speed = {"excited": 1.09, "victory": 1.12, "dramatic": 0.94,
                         "heartbreak": 0.88, "shy": 0.93, "smug": 1.02}.get(mood, 1.0)
                engine.setProperty("rate", max(130, min(240, round(self.rate * speed))))
                engine.say(text)
                engine.runAndWait()
            engine.stop()
        except Exception as exc:
            self._error = exc
            self._ready.set()

    def speak(self, text: str, mood: str = "happy") -> None:
        """Queue local speech with subtle mood-based pacing; no cloud voice calls."""
        if not text:
            return
        if self._closed:
            raise RuntimeError("The local speech engine is closed.")
        if self._error is not None or not self._thread.is_alive():
            raise RuntimeError(f"Local speech engine failed: {self._error or 'worker stopped'}")
        self._queue.put((text, mood))

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._thread.is_alive():
            self._queue.put(None)
            self._thread.join(timeout=3)


class VoskVoiceListener:
    """Listen locally for 'Hey Rooki' or a one-shot F2 push-to-talk request."""

    def __init__(self, model_path: Path, on_command: Callable[[VoiceCommand], None],
                 sample_rate: int = 16000,
                 on_status: Callable[[str], None] | None = None) -> None:
        self.model_path = Path(model_path)
        self.on_command = on_command
        self.sample_rate = sample_rate
        self.on_status = on_status or (lambda _status: None)

    def run(self, stop_event: threading.Event) -> None:
        if not self.model_path.is_dir():
            raise FileNotFoundError(
                f"Vosk model folder not found: {self.model_path}. "
                "Download and extract the small English model; see README.md."
            )
        try:
            import keyboard
            import sounddevice as sd
            from vosk import KaldiRecognizer, Model, SetLogLevel
        except ImportError as exc:
            raise RuntimeError('Install voice support with: pip install -e ".[voice]"') from exc

        self.on_status("Loading offline speech model…")
        SetLogLevel(-1)
        model = Model(str(self.model_path))
        recognizer = KaldiRecognizer(model, self.sample_rate)
        audio_queue: queue.Queue[bytes] = queue.Queue(maxsize=32)
        ptt_requested = threading.Event()
        wake_armed = False

        def audio_callback(indata, _frames, _time_info, _status) -> None:
            try:
                audio_queue.put_nowait(bytes(indata))
            except queue.Full:
                pass

        hotkey = keyboard.add_hotkey("F2", ptt_requested.set, suppress=False)
        try:
            with sd.RawInputStream(
                samplerate=self.sample_rate, blocksize=8000, dtype="int16",
                channels=1, callback=audio_callback,
            ):
                message = 'Rooki voice ready. Say "Hey Rooki" or tap F2, then speak.'
                print(message, flush=True)
                self.on_status("Listening • say Hey Rooki or press F2")
                while not stop_event.is_set():
                    try:
                        audio = audio_queue.get(timeout=0.25)
                    except queue.Empty:
                        continue
                    if not recognizer.AcceptWaveform(audio):
                        continue
                    result = json.loads(recognizer.Result())
                    transcript = str(result.get("text", "")).strip().casefold()
                    if not transcript:
                        continue

                    if ptt_requested.is_set():
                        ptt_requested.clear()
                        wake_armed = False
                        command_text = transcript
                    elif "hey rooki" in transcript:
                        wake_armed = False
                        command_text = transcript.split("hey rooki", 1)[1].strip()
                        if not command_text:
                            wake_armed = True
                            continue
                    elif wake_armed:
                        wake_armed = False
                        command_text = transcript
                    else:
                        continue

                    command = parse_command(command_text)
                    if command is not None:
                        self.on_command(command)
        finally:
            keyboard.remove_hotkey(hotkey)
            self.on_status("Microphone stopped")
