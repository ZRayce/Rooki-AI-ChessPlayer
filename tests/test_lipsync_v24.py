"""Tests for Milestone 2: Audio-reactive RMS lip-sync analyzer and sprite mapping."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
import wave

import numpy as np

from rooki.avatar_assets import AVATAR_ASSETS_DIR, AVATAR_SPRITE_FILES, sprite_key_for_emotion
from rooki.lipsync import (
    LipSyncAnalyzer,
    LipSyncState,
    compute_pcm_envelope,
    compute_rms,
    extract_mp3_activity_envelope,
    load_wav_pcm,
)
from rooki.stream_overlay import OverlayState


class LipSyncTests(unittest.TestCase):
    def test_rms_of_silence_is_zero(self) -> None:
        self.assertEqual(compute_rms(np.zeros(480, dtype=np.float32)), 0.0)
        self.assertEqual(compute_rms(np.zeros((480, 2), dtype=np.int16)), 0.0)
        self.assertEqual(compute_rms(np.array([], dtype=np.float32)), 0.0)

    def test_rms_increases_with_amplitude(self) -> None:
        t = np.linspace(0.0, 0.05, 800, endpoint=False)
        quiet = 0.05 * np.sin(2 * np.pi * 440 * t)
        medium = 0.25 * np.sin(2 * np.pi * 440 * t)
        loud = 0.80 * np.sin(2 * np.pi * 440 * t)
        r_q, r_m, r_l = compute_rms(quiet), compute_rms(medium), compute_rms(loud)
        self.assertGreater(r_m, r_q)
        self.assertGreater(r_l, r_m)
        self.assertLessEqual(r_l, 1.0)

    def test_smoothing_reduces_abrupt_jump(self) -> None:
        analyzer = LipSyncAnalyzer(alpha=0.35, gain=1.0, noise_floor=0.0)
        s1 = analyzer.process_amplitude(0.8, speaking=True, now=1.0)
        self.assertLess(s1.rms, 0.5)
        self.assertGreater(s1.rms, 0.1)
        s2 = analyzer.process_amplitude(0.8, speaking=True, now=1.04)
        self.assertGreater(s2.rms, s1.rms)

    def test_hysteresis_prevents_boundary_chatter(self) -> None:
        analyzer = LipSyncAnalyzer(
            alpha=1.0,
            gain=1.0,
            noise_floor=0.0,
            open_enter=0.10,
            open_exit=0.05,
            wide_enter=0.30,
            wide_exit=0.20,
        )
        # Enter half_open at 0.12
        self.assertEqual(analyzer.process_amplitude(0.12, now=1.0).mouth, "half_open")
        # Slight dip to 0.07 stays half_open (above open_exit=0.05) — no chatter!
        self.assertEqual(analyzer.process_amplitude(0.07, now=1.04).mouth, "half_open")
        # Enter wide_open at 0.35
        self.assertEqual(analyzer.process_amplitude(0.35, now=1.08).mouth, "wide_open")
        # Slight dip to 0.24 stays wide_open (above wide_exit=0.20)
        self.assertEqual(analyzer.process_amplitude(0.24, now=1.12).mouth, "wide_open")
        # Drop below wide_exit -> half_open
        self.assertEqual(analyzer.process_amplitude(0.15, now=1.16).mouth, "half_open")
        # Drop below open_exit -> closed
        self.assertEqual(analyzer.process_amplitude(0.02, now=1.20).mouth, "closed")

    def test_stop_and_reset_close_mouth_immediately(self) -> None:
        analyzer = LipSyncAnalyzer(alpha=0.5, gain=2.0)
        for step in range(5):
            st = analyzer.process_amplitude(0.4, speaking=True, now=float(step))
        self.assertEqual(st.mouth, "wide_open")
        stopped = analyzer.process_amplitude(0.4, speaking=False, now=6.0)
        self.assertEqual(stopped.mouth, "closed")
        self.assertEqual(stopped.rms, 0.0)
        self.assertFalse(stopped.speaking)

        analyzer.process_amplitude(0.4, speaking=True, now=7.0)
        interrupted = analyzer.reset(now=7.1)
        self.assertEqual(interrupted.mouth, "closed")
        self.assertEqual(interrupted.rms, 0.0)
        self.assertFalse(interrupted.speaking)

    def test_multiple_sample_rates_and_channel_layouts(self) -> None:
        for sr in (8000, 16000, 22050, 44100, 48000):
            n = int(sr * 0.2)
            t = np.linspace(0.0, 0.2, n, endpoint=False)
            mono_f32 = (0.3 * np.sin(2 * np.pi * 300 * t)).astype(np.float32)
            stereo_i16 = np.stack([mono_f32, mono_f32], axis=1)
            stereo_i16 = (stereo_i16 * 32767.0).astype(np.int16)
            env_mono = compute_pcm_envelope(mono_f32, sr, hz=25)
            env_stereo = compute_pcm_envelope(stereo_i16, sr, hz=25)
            self.assertGreaterEqual(len(env_mono), 4)
            self.assertEqual(len(env_mono), len(env_stereo))
            self.assertAlmostEqual(env_mono[1], env_stereo[1], delta=0.02)

    def test_wav_decode_and_mp3_graceful_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            wav_path = Path(td) / "tone.wav"
            sr = 16000
            t = np.linspace(0.0, 0.2, int(sr * 0.2), endpoint=False)
            samples = (0.4 * np.sin(2 * np.pi * 440 * t) * 32767.0).astype(np.int16)
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(samples.tobytes())
            pcm, out_sr = load_wav_pcm(wav_path)
            self.assertEqual(out_sr, sr)
            self.assertGreater(compute_rms(pcm), 0.2)

            # Missing MP3 degrades gracefully without raising
            missing_env, missing_dur = extract_mp3_activity_envelope(Path(td) / "nope.mp3")
            self.assertEqual(missing_env, [])
            self.assertEqual(missing_dur, 0.0)

    def test_three_mouth_states_sprite_mapping_and_asset_exists(self) -> None:
        self.assertIn("mouth_half", AVATAR_SPRITE_FILES)
        self.assertTrue((AVATAR_ASSETS_DIR / AVATAR_SPRITE_FILES["mouth_half"]).is_file())
        self.assertEqual(sprite_key_for_emotion("amused", speaking=True, mouth="closed"), "idle")
        self.assertEqual(sprite_key_for_emotion("amused", speaking=True, mouth="half_open"), "mouth_half")
        self.assertEqual(sprite_key_for_emotion("amused", speaking=True, mouth="wide_open"), "happy")
        self.assertEqual(sprite_key_for_emotion("smug", speaking=True, mouth="half_open"), "smug_half")
        self.assertEqual(sprite_key_for_emotion("smug", speaking=True, mouth="wide_open"), "smug_talk")
        # Legacy mouth_open bool compatibility preserved
        self.assertEqual(sprite_key_for_emotion("amused", speaking=True, mouth_open=True), "happy")

    def test_overlay_state_tracks_and_resets_lipsync(self) -> None:
        ov = OverlayState()
        ov.update(avatar_state="speaking", lip_rms=0.42, lip_mouth="wide_open")
        snap = ov.snapshot()
        self.assertEqual(snap["lip_mouth"], "wide_open")
        self.assertAlmostEqual(snap["lip_rms"], 0.42, places=3)
        # Returning to idle resets mouth to closed & rms to 0.0
        ov.update(avatar_state="idle")
        snap2 = ov.snapshot()
        self.assertEqual(snap2["lip_mouth"], "closed")
        self.assertEqual(snap2["lip_rms"], 0.0)


if __name__ == "__main__":
    unittest.main()
