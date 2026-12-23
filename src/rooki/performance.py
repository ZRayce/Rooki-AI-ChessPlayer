"""Hardware-aware performance presets (Potato PC / Balanced / Studio Ultra).

Designed so Rooki runs smoothly even on 2-4 core budget laptops with 4-8 GB RAM
and integrated graphics while streaming or playing chess.
"""
from __future__ import annotations

import ctypes
from dataclasses import dataclass
import os
import sys
from typing import Any


@dataclass(frozen=True)
class HardwareInfo:
    cpu_cores: int
    ram_gb: float | None
    platform: str

    @property
    def summary(self) -> str:
        ram_str = f"{self.ram_gb:.1f} GB RAM" if self.ram_gb is not None else "RAM unknown"
        return f"{self.cpu_cores} CPU thread(s), {ram_str}"


@dataclass(frozen=True)
class PerformancePreset:
    name: str
    label: str
    description: str
    stockfish_threads: int
    stockfish_hash_mb: int
    stockfish_movetime_ms: int
    vision_fps: int
    rms_publish_hz: int
    low_effects_mode: bool
    max_particles: int
    overlay_target_fps: int
    potato_mode: bool
    board_supersample: int
    hide_preview: bool


PERFORMANCE_PRESETS: dict[str, PerformancePreset] = {
    "potato": PerformancePreset(
        name="potato",
        label="🥔 Potato PC",
        description="Ultra-light CPU/GPU: 1-thread engine (16MB), 6 FPS vision, 24 FPS blur-free OBS overlay, 1x crisp board.",
        stockfish_threads=1,
        stockfish_hash_mb=16,
        stockfish_movetime_ms=220,
        vision_fps=6,
        rms_publish_hz=15,
        low_effects_mode=True,
        max_particles=16,
        overlay_target_fps=24,
        potato_mode=True,
        board_supersample=1,
        hide_preview=True,
    ),
    "balanced": PerformancePreset(
        name="balanced",
        label="⚖ Balanced",
        description="Great all-rounder: 2-thread engine (64MB), 10 FPS vision, 60 FPS animated OBS overlay, 2x board.",
        stockfish_threads=2,
        stockfish_hash_mb=64,
        stockfish_movetime_ms=450,
        vision_fps=10,
        rms_publish_hz=25,
        low_effects_mode=False,
        max_particles=60,
        overlay_target_fps=60,
        potato_mode=False,
        board_supersample=2,
        hide_preview=True,
    ),
    "studio": PerformancePreset(
        name="studio",
        label="🚀 Studio Ultra",
        description="High-spec streaming rig: 4-thread engine (128MB), 15 FPS vision, full 60 FPS effects, 3x supersampled board.",
        stockfish_threads=4,
        stockfish_hash_mb=128,
        stockfish_movetime_ms=600,
        vision_fps=15,
        rms_publish_hz=30,
        low_effects_mode=False,
        max_particles=80,
        overlay_target_fps=60,
        potato_mode=False,
        board_supersample=3,
        hide_preview=False,
    ),
}


def _detect_ram_gb() -> float | None:
    if sys.platform == "win32":
        try:
            class _MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MemoryStatusEx()
            stat.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return round(stat.ullTotalPhys / (1024.0 ** 3), 2)
        except Exception:
            return None
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        if pages > 0 and page_size > 0:
            return round((pages * page_size) / (1024.0 ** 3), 2)
    except Exception:
        pass
    return None


def detect_hardware() -> HardwareInfo:
    """Detect local CPU thread count and total RAM safely using stdlib only."""
    cores = max(1, int(os.cpu_count() or 2))
    return HardwareInfo(cpu_cores=cores, ram_gb=_detect_ram_gb(), platform=sys.platform)


def recommend_performance_preset(hw: HardwareInfo | None = None) -> PerformancePreset:
    """Recommend Potato / Balanced / Studio Ultra based on detected hardware."""
    info = hw or detect_hardware()
    if info.cpu_cores <= 4 or (info.ram_gb is not None and info.ram_gb <= 8.5):
        return PERFORMANCE_PRESETS["potato"]
    if info.cpu_cores >= 12 and (info.ram_gb is None or info.ram_gb >= 15.5):
        return PERFORMANCE_PRESETS["studio"]
    return PERFORMANCE_PRESETS["balanced"]


def get_performance_preset(name: str) -> PerformancePreset:
    return PERFORMANCE_PRESETS.get((name or "balanced").strip().lower(), PERFORMANCE_PRESETS["balanced"])


def apply_performance_preset(settings: Any, preset_name: str, *, hw: HardwareInfo | None = None) -> PerformancePreset:
    """Apply a named preset (`potato`, `balanced`, `studio`, or `auto`) onto `RookiSettings`."""
    key = (preset_name or "balanced").strip().lower()
    preset = recommend_performance_preset(hw) if key == "auto" else get_performance_preset(key)
    cores = (hw or detect_hardware()).cpu_cores
    safe_threads = max(1, min(preset.stockfish_threads, max(1, cores // 2) if cores > 1 else 1))

    settings.performance_preset = preset.name
    settings.potato_mode = preset.potato_mode
    settings.stockfish_threads = safe_threads
    settings.stockfish_hash_mb = preset.stockfish_hash_mb
    settings.stockfish_movetime_ms = preset.stockfish_movetime_ms
    settings.vision_fps = preset.vision_fps
    settings.rms_publish_hz = preset.rms_publish_hz
    settings.low_effects_mode = preset.low_effects_mode
    settings.max_particles = preset.max_particles
    settings.overlay_target_fps = preset.overlay_target_fps
    settings.board_supersample = preset.board_supersample
    settings.hide_preview = preset.hide_preview
    if hasattr(settings, "validate"):
        settings.validate()
    return preset
