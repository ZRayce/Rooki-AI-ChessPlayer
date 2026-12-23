"""Tests for Rooki's proprietary asset provenance, invisible watermark, and SHA-256 manifest."""
from __future__ import annotations

import unittest

import cv2
import numpy as np

from rooki.integrity import (
    OWNER_TAG,
    embed_lsb_watermark,
    extract_lsb_watermark,
    inject_png_copyright_chunk,
    read_png_copyright_chunk,
    verify_avatar_manifest,
)


class AssetIntegrityTests(unittest.TestCase):
    def test_lsb_watermark_roundtrip_and_tamper_detection(self) -> None:
        img = np.full((64, 64, 4), (120, 140, 180, 255), dtype=np.uint8)
        marked = embed_lsb_watermark(img, OWNER_TAG)
        self.assertEqual(extract_lsb_watermark(marked), OWNER_TAG)
        # Pixel diff is strictly <= 1 on blue channel only
        self.assertLessEqual(int(np.max(np.abs(marked.astype(int) - img.astype(int)))), 1)
        # Flipping a payload bit triggers CRC failure
        tampered = marked.copy()
        tampered[0, 60, 0] ^= 1
        self.assertIsNone(extract_lsb_watermark(tampered))

    def test_png_copyright_chunk_roundtrip(self) -> None:
        img = np.full((16, 16, 4), (100, 100, 140, 255), dtype=np.uint8)
        ok, buf = cv2.imencode(".png", img)
        self.assertTrue(ok)
        stamped = inject_png_copyright_chunk(buf.tobytes(), "Copyright (c) 2026 ZRayce.")
        self.assertEqual(read_png_copyright_chunk(stamped), "Copyright (c) 2026 ZRayce.")

    def test_all_shipped_avatar_assets_pass_provenance_check(self) -> None:
        results = verify_avatar_manifest()
        self.assertEqual(len(results), 17)
        for r in results:
            self.assertTrue(r.ok, f"Provenance failed for {r.filename}: {r.detail}")
            self.assertTrue(r.sha256_ok)
            self.assertTrue(r.watermark_ok)
            self.assertTrue(r.copyright_ok)


if __name__ == "__main__":
    unittest.main()
