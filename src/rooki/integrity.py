"""Cryptographic asset provenance, invisible forensic LSB watermark, and SHA-256 integrity check.

Run directly:
    python -m rooki.integrity          # verify manifest + embedded watermarks + copyright chunks
    python -m rooki.integrity --seal   # embed watermark/tEXt into avatar PNGs and write MANIFEST.sha256
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import struct
import zlib

import cv2
import numpy as np

from .avatar_assets import ALLOWED_AVATAR_FILES, AVATAR_ASSETS_DIR

OWNER_TAG = "ROOKI-OWNED:ZRayce:2026"
COPYRIGHT_TEXT = "Copyright (c) 2026 ZRayce. All Rights Reserved — ROOKI.exe V3"
MANIFEST_PATH = AVATAR_ASSETS_DIR / "MANIFEST.sha256"
_MAGIC = b"RKIP\x01"
_PNG_SIG = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class AssetIntegrityResult:
    filename: str
    ok: bool
    sha256_ok: bool
    watermark_ok: bool
    copyright_ok: bool
    detail: str


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _pack_payload(tag: str = OWNER_TAG) -> bytes:
    raw = tag.encode("utf-8")
    if len(raw) > 200:
        raise ValueError("Watermark tag too long (max 200 bytes).")
    body = _MAGIC + bytes([len(raw)]) + raw
    crc = zlib.crc32(body) & 0xFFFF
    return body + struct.pack(">H", crc)


def _select_opaque_coords(img_bgra: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Select interior opaque pixels strictly away from edges and pure white/black extremes."""
    alpha = img_bgra[:, :, 3]
    b, g, r = img_bgra[:, :, 0], img_bgra[:, :, 1], img_bgra[:, :, 2]
    max_c = np.maximum(np.maximum(b, g), r)
    min_c = np.minimum(np.minimum(b, g), r)
    mask = (alpha == 255) & (min_c >= 12) & (max_c <= 245)
    ys, xs = np.where(mask)
    return ys, xs


def embed_lsb_watermark(img_bgra: np.ndarray, tag: str = OWNER_TAG) -> np.ndarray:
    """Embed an imperceptible (±1/255) CRC-checked ownership mark in opaque blue-channel LSBs."""
    payload = _pack_payload(tag)
    bits = np.unpackbits(np.frombuffer(payload, dtype=np.uint8))
    ys, xs = _select_opaque_coords(img_bgra)
    if len(ys) < len(bits):
        raise ValueError(f"Not enough opaque interior pixels ({len(ys)}) for {len(bits)}-bit watermark.")
    out = img_bgra.copy()
    sel_y = ys[: len(bits)]
    sel_x = xs[: len(bits)]
    out[sel_y, sel_x, 0] = (out[sel_y, sel_x, 0] & 0xFE) | bits.astype(np.uint8)
    return out


def extract_lsb_watermark(img_bgra: np.ndarray) -> str | None:
    """Read and CRC-verify the embedded ownership tag from opaque blue-channel LSBs."""
    ys, xs = _select_opaque_coords(img_bgra)
    header_bits = (len(_MAGIC) + 1) * 8
    if len(ys) < header_bits + 16:
        return None
    raw_hdr_bits = img_bgra[ys[:header_bits], xs[:header_bits], 0] & 1
    hdr = np.packbits(raw_hdr_bits).tobytes()
    if not hdr.startswith(_MAGIC):
        return None
    length = hdr[len(_MAGIC)]
    total_bytes = len(_MAGIC) + 1 + length + 2
    total_bits = total_bytes * 8
    if len(ys) < total_bits:
        return None
    all_bits = img_bgra[ys[:total_bits], xs[:total_bits], 0] & 1
    blob = np.packbits(all_bits).tobytes()
    body = blob[:-2]
    expected_crc = struct.unpack(">H", blob[-2:])[0]
    actual_crc = zlib.crc32(body) & 0xFFFF
    if expected_crc != actual_crc:
        return None
    return body[len(_MAGIC) + 1 :].decode("utf-8", errors="strict")


def _png_text_chunk(key: str, value: str) -> bytes:
    data = key.encode("latin-1") + b"\x00" + value.encode("latin-1", errors="replace")
    crc = zlib.crc32(b"tEXt" + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + b"tEXt" + data + struct.pack(">I", crc)


def inject_png_copyright_chunk(png_bytes: bytes, text: str = COPYRIGHT_TEXT) -> bytes:
    """Insert/replace a standard PNG tEXt Copyright chunk right before IEND."""
    if not png_bytes.startswith(_PNG_SIG):
        raise ValueError("Invalid PNG file header.")
    pos = len(_PNG_SIG)
    out = bytearray(_PNG_SIG)
    injected = False
    while pos + 8 <= len(png_bytes):
        length = struct.unpack(">I", png_bytes[pos : pos + 4])[0]
        ctype = png_bytes[pos + 4 : pos + 8]
        chunk_end = pos + 12 + length
        chunk = png_bytes[pos:chunk_end]
        if ctype == b"tEXt" and png_bytes[pos + 8 : pos + 18] == b"Copyright\x00":
            pos = chunk_end
            continue
        if ctype == b"IEND" and not injected:
            out.extend(_png_text_chunk("Copyright", text))
            out.extend(_png_text_chunk("Author", "ZRayce"))
            injected = True
        out.extend(chunk)
        pos = chunk_end
    return bytes(out)


def read_png_copyright_chunk(png_bytes: bytes) -> str | None:
    if not png_bytes.startswith(_PNG_SIG):
        return None
    pos = len(_PNG_SIG)
    while pos + 8 <= len(png_bytes):
        length = struct.unpack(">I", png_bytes[pos : pos + 4])[0]
        ctype = png_bytes[pos + 4 : pos + 8]
        data = png_bytes[pos + 8 : pos + 8 + length]
        if ctype == b"tEXt" and data.startswith(b"Copyright\x00"):
            return data[10:].decode("latin-1", errors="replace")
        pos += 12 + length
    return None


def seal_avatar_assets(asset_dir: Path = AVATAR_ASSETS_DIR) -> dict[str, dict]:
    """Embed forensic watermark + Copyright tEXt chunk into all avatar PNGs and write MANIFEST.sha256."""
    manifest: dict[str, dict] = {}
    for name in sorted(ALLOWED_AVATAR_FILES):
        path = asset_dir / name
        if not path.is_file():
            continue
        img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        if img is None or img.ndim != 3 or img.shape[2] != 4:
            raise ValueError(f"Expected RGBA PNG for {name}")
        marked = embed_lsb_watermark(img, OWNER_TAG)
        ok, buf = cv2.imencode(".png", marked)
        if not ok:
            raise RuntimeError(f"Failed to encode {name}")
        final_bytes = inject_png_copyright_chunk(buf.tobytes(), COPYRIGHT_TEXT)
        path.write_bytes(final_bytes)
        manifest[name] = {
            "sha256": hashlib.sha256(final_bytes).hexdigest(),
            "shape": list(marked.shape),
            "owner_tag": OWNER_TAG,
        }
    manifest_file = asset_dir / "MANIFEST.sha256"
    payload = {
        "copyright": COPYRIGHT_TEXT,
        "owner": "ZRayce",
        "files": manifest,
    }
    manifest_file.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def verify_avatar_manifest(asset_dir: Path = AVATAR_ASSETS_DIR) -> list[AssetIntegrityResult]:
    """Verify SHA-256 hash, invisible forensic LSB watermark, and PNG Copyright chunk."""
    manifest_file = asset_dir / "MANIFEST.sha256"
    if not manifest_file.is_file():
        return [AssetIntegrityResult("MANIFEST.sha256", False, False, False, False, "manifest missing")]
    data = json.loads(manifest_file.read_text(encoding="utf-8"))
    files = data.get("files", {})
    results: list[AssetIntegrityResult] = []
    for name in sorted(ALLOWED_AVATAR_FILES):
        path = asset_dir / name
        meta = files.get(name)
        if not path.is_file() or not meta:
            results.append(AssetIntegrityResult(name, False, False, False, False, "missing file or manifest entry"))
            continue
        blob = path.read_bytes()
        sha_ok = hashlib.sha256(blob).hexdigest() == meta.get("sha256")
        img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        wm = extract_lsb_watermark(img) if (img is not None and img.ndim == 3 and img.shape[2] == 4) else None
        wm_ok = wm == OWNER_TAG
        cp = read_png_copyright_chunk(blob)
        cp_ok = bool(cp and "ZRayce" in cp)
        ok = sha_ok and wm_ok and cp_ok
        parts = []
        if not sha_ok:
            parts.append("hash mismatch")
        if not wm_ok:
            parts.append("watermark missing/invalid")
        if not cp_ok:
            parts.append("copyright chunk missing")
        results.append(AssetIntegrityResult(name, ok, sha_ok, wm_ok, cp_ok, "OK" if ok else ", ".join(parts)))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify or seal Rooki's proprietary asset provenance.")
    parser.add_argument("--seal", action="store_true", help="Embed forensic watermark + copyright chunks and rebuild MANIFEST.sha256.")
    args = parser.parse_args()
    if args.seal:
        manifest = seal_avatar_assets()
        print(f"Sealed {len(manifest)} avatar PNGs and wrote {MANIFEST_PATH}")
        return
    results = verify_avatar_manifest()
    failed = [r for r in results if not r.ok]
    for r in results:
        tag = "OK  " if r.ok else "FAIL"
        print(f"[{tag}] {r.filename:24s} sha={r.sha256_ok} wm={r.watermark_ok} cp={r.copyright_ok} ({r.detail})")
    print(f"Checked {len(results)} assets | {len(failed)} failures")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
