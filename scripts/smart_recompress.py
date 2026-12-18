#!/usr/bin/env python3
"""Detect archives that are NOT compressed near the best achievable ratio.

Probes a small sample of each archive, recompresses that sample with xz -9e
(custom extreme preset), and compares ratios. Files that can be improved are
written to --out so the workflow can unpack them (and delete the original)
before the final maximum-ratio compression pass.

Nothing is modified here: this is detection only.
"""
from __future__ import annotations

import argparse
import bz2
import gzip
import lzma
import os
import re
import subprocess
import sys
import zipfile
import zlib

SAMPLE_BYTES = 4 * 1024 * 1024
CHUNK = 64 * 1024
RATIO_THRESHOLD = 0.98  # candidate must be >=2% smaller to count as "improvable"


def magic_kind(path: str) -> str | None:
    with open(path, "rb") as fh:
        head = fh.read(262)
    if head.startswith(b"PK\x03\x04"):
        return "zip"
    if head.startswith(b"\x1f\x8b"):
        return "gzip"
    if head.startswith(b"BZh"):
        return "bzip2"
    if head.startswith(b"\xfd7zXZ\x00"):
        return "xz"
    if head.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "7z"
    if head.startswith(b"Rar!\x1a\x07"):
        return "rar"
    if head[257:262] == b"ustar":
        return "tar"
    return None


def best_ratio(sample: bytes) -> float:
    packed = lzma.compress(
        sample, format=lzma.FORMAT_XZ, preset=9 | lzma.PRESET_EXTREME
    )
    return len(packed) / len(sample) if sample else 1.0


def probe_stream(path: str, factory) -> tuple[float, str]:
    """Decompress a sample, compare its original ratio with xz -9e."""
    parts: list[bytes] = []
    produced = 0
    fed = 0
    with open(path, "rb") as fh:
        dec = factory()
        while produced < SAMPLE_BYTES:
            chunk = fh.read(CHUNK)
            if not chunk:
                break
            fed += len(chunk)
            try:
                out = dec.decompress(chunk)
            except Exception:
                break
            parts.append(out)
            produced += len(out)
            if getattr(dec, "eof", False):
                break
    if produced == 0:
        return 1.0, "could not sample stream"
    sample = b"".join(parts)[:SAMPLE_BYTES]
    original_ratio = fed / produced
    candidate = best_ratio(sample)
    return candidate / original_ratio, (
        f"original ratio ~{original_ratio:.3f}, xz -9e ~{candidate:.3f}"
    )


def probe_zip(path: str) -> tuple[float, str]:
    with zipfile.ZipFile(path) as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if not infos:
            return 1.0, "empty zip"
        for info in infos:
            if info.compress_type == zipfile.ZIP_STORED:
                return 0.0, "contains STORED (uncompressed) entries"
        info = infos[0]
        if not info.file_size:
            return 1.0, "first entry is empty"
        with zf.open(info) as fh:
            sample = fh.read(SAMPLE_BYTES)
        original_ratio = info.compress_size / info.file_size
    candidate = best_ratio(sample)
    return candidate / original_ratio, (
        f"zip deflate ratio ~{original_ratio:.3f}, xz -9e ~{candidate:.3f}"
    )


def probe_7z(path: str) -> tuple[float, str]:
    try:
        result = subprocess.run(
            ["7z", "l", "-slt", path],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return 1.0, "7z unavailable for probing"
    methods = re.findall(r"^Method = (.+)$", result.stdout, re.M)
    weak = [m.strip() for m in methods if re.search(r"copy|deflate|store", m, re.I)]
    if weak:
        return 0.0, f"weak method(s): {', '.join(sorted(set(weak))[:3])}"
    return 1.0, "7z/LZMA family already strong"


def analyze(path: str) -> tuple[bool, str, str]:
    kind = magic_kind(path)
    if kind is None:
        return False, "not an archive", "skip"
    try:
        if kind == "zip":
            ratio, why = probe_zip(path)
        elif kind == "gzip":
            ratio, why = probe_stream(
                path, lambda: zlib.decompressobj(16 + zlib.MAX_WBITS)
            )
        elif kind == "bzip2":
            ratio, why = probe_stream(path, bz2.BZ2Decompressor)
        elif kind == "xz":
            ratio, why = probe_stream(path, lzma.LZMADecompressor)
        elif kind in ("7z", "rar"):
            ratio, why = probe_7z(path)
        else:
            return False, "plain tar (no compression layer)", "skip"
    except Exception as exc:
        return False, f"probe failed: {exc}", "skip"

    improvable = ratio < RATIO_THRESHOLD
    return improvable, why, kind


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--payload", required=True)
    ap.add_argument("--format", default="xz", help="target format (informational)")
    ap.add_argument("--out", required=True, help="file to write improvable paths to")
    args = ap.parse_args()

    candidates: list[str] = []
    for name in sorted(os.listdir(args.payload)):
        path = os.path.join(args.payload, name)
        if not os.path.isfile(path) or os.path.islink(path):
            continue
        improvable, why, kind = analyze(path)
        verdict = "IMPROVABLE" if improvable else "already near max"
        print(f"[{kind or 'file'}] {name}: {verdict} ({why})", flush=True)
        if improvable:
            candidates.append(os.path.abspath(path))

    with open(args.out, "w", encoding="utf-8") as fh:
        for path in candidates:
            fh.write(path + "\n")
    print(f"Detected {len(candidates)} file(s) to unpack and recompress.", flush=True)


if __name__ == "__main__":
    main()
