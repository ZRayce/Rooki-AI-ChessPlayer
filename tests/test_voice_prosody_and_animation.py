"""Tests for expressive human voice prosody, warm DSP polish, and 2.5D Live2D-style avatar rig."""
from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET

import numpy as np

from rooki.settings import RookiSettings
from rooki.stream_overlay import AVATAR_ONLY_HTML, OVERLAY_HTML
from rooki.voice_prosody import (
    HUMAN_NEURAL_VOICES,
    build_azure_ssml,
    plan_expressive_clauses,
    polish_human_voice_pcm,
    split_expressive_clauses,
)


class VoiceProsodyAndAnimationTests(unittest.TestCase):
    def test_defaults_use_natural_young_adult_voice_and_zero_pitch_shift(self) -> None:
        settings = RookiSettings()
        self.assertEqual(settings.tts_voice, "en-US-AvaMultilingualNeural")
        self.assertEqual(settings.tts_pitch_semitones, 0.0)
        voice_ids = [vid for vid, _desc in HUMAN_NEURAL_VOICES]
        self.assertNotIn("en-US-AnaNeural", voice_ids)
        self.assertNotIn("en-GB-MaisieNeural", voice_ids)

    def test_clause_planner_produces_distinct_human_emotional_contours_and_pauses(self) -> None:
        line = "WAIT— Qxf7?! Nooo, my rook is gone... Okay, let's fight back!"
        clauses = plan_expressive_clauses(line, mood="happy")
        self.assertEqual(len(clauses), 4)
        # clauses[1] ("Qxf7?!") is surprised; clauses[2] ("Nooo, my rook is gone...") is heartbreak/ellipsis slowdown
        self.assertGreater(clauses[0].pause_after_ms, 0)
        self.assertEqual(clauses[-1].pause_after_ms, 0)
        self.assertEqual(clauses[1].emotion_style, "surprised")
        self.assertEqual(clauses[2].emotion_style, "heartbreak")
        self.assertGreater(clauses[1].pitch_hz, clauses[2].pitch_hz)
        self.assertLess(clauses[2].rate_pct, clauses[1].rate_pct)

    def test_moods_produce_distinct_prosody_profiles(self) -> None:
        excited = plan_expressive_clauses("Great move!", mood="excited")[0]
        sad = plan_expressive_clauses("That hurts.", mood="heartbreak")[0]
        smug = plan_expressive_clauses("Calculated.", mood="smug")[0]
        shy = plan_expressive_clauses("Thank you.", mood="shy")[0]
        self.assertGreater(excited.rate_pct, sad.rate_pct)
        self.assertGreater(excited.pitch_hz, smug.pitch_hz)
        self.assertLess(shy.volume_pct, excited.volume_pct)
        self.assertEqual(excited.ssml_style, "excited")
        self.assertEqual(sad.ssml_style, "sad")

    def test_azure_ssml_is_valid_xml_with_express_as(self) -> None:
        clauses = plan_expressive_clauses("Checkmate! What a game & tactic!", mood="excited")
        ssml = build_azure_ssml(clauses, "en-US-AriaNeural")
        self.assertIn("mstts:express-as", ssml)
        self.assertIn("&amp;", ssml)
        root = ET.fromstring(ssml)
        self.assertTrue(root.tag.endswith("speak"))

    def test_warm_human_dsp_preserves_natural_timing_at_zero_semitones(self) -> None:
        sr = 16000
        t = np.linspace(0.0, 0.25, int(sr * 0.25), endpoint=False)
        wave_in = (0.35 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        polished, out_sr = polish_human_voice_pcm(wave_in, sr, semitones=0.0, warmth=0.25)
        self.assertEqual(out_sr, sr)
        self.assertEqual(polished.shape, wave_in.shape)
        self.assertLessEqual(float(np.max(np.abs(polished))), 1.0)

    def test_overlay_and_avatar_include_live2d_style_rig_and_crossfade(self) -> None:
        for html_doc in (OVERLAY_HTML, AVATAR_ONLY_HTML):
            self.assertIn('id="rookiRig"', html_doc)
            self.assertIn('id="rookiImgPrev"', html_doc)
            self.assertIn("swapSpriteSmooth", html_doc)
            self.assertIn("triggerEmotionImpulse", html_doc)
            self.assertIn("perspective(880px)", html_doc)


if __name__ == "__main__":
    unittest.main()
