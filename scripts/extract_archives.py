#!/usr/bin/env python3
"""Extract downloaded archives inside payload so they can be recompressed.

Only used when the `extract_archives` input is true. Archives that already
contain compressed data (zip/media) may not shrink further; this is opt-in.
"""
from __future__ import annotations

import bz2
import gzip
import lzma
import os
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile

ARCHIVE_RE = re.compile(
    r"\.(zip|tar|tgz|tbz2|txz|tar\.(gz|bz2|xz)|gz|bz2|xz|7z|rar)$", re.I
)
STRIP_RE = re.compile(
    r"\.(tar\.(gz|bz2|xz)|tgz|tbz2|txz|zip|gz|bz2|xz|7z|rar)$", re.I
)


def safe_target(dest: str, name: str) -> str:
    root = os.path.realpath(dest)
    target = os.path.realpath(os.path.join(dest, name))
    if target != root and not target.startswith(root + os.sep):
        raise ValueError(f"unsafe path in archive: {name}")
    return target


def extract_tar(path: str, dest: str) -> None:
    with tarfile.open(path) as tf:
        for member in tf.getmembers():
            safe_target(dest, member.name)
        try:
            tf.extractall(dest, filter="data")
        except TypeError:  # Python < 3.12
            tf.extractall(dest)


def extract_zip(path: str, dest: str) -> None:
    with zipfile.ZipFile(path) as zf:
        for name in zf.namelist():
            safe_target(dest, name)
        zf.extractall(dest)


def extract_7z(path: str, dest: str) -> None:
    subprocess.run(
        ["7z", "x", "-y", f"-o{dest}", path],
        check=True,
        stdout=subprocess.DEVNULL,
    )


def decompress_single(path: str, dest: str, name: str) -> None:
    lower = name.lower()
    if lower.endswith(".gz"):
        opener = gzip.open
    elif lower.endswith(".bz2"):
        opener = bz2.open
    elif lower.endswith(".xz"):
        opener = lzma.open
    else:
        raise ValueError("unsupported single-stream format")
    out_name = STRIP_RE.sub("", name) or "decompressed"
    with opener(path, "rb") as src, open(os.path.join(dest, out_name), "wb") as dst:
        shutil.copyfileobj(src, dst)


def main(payload: str, only: set[str] | None = None) -> None:
    for name in sorted(os.listdir(payload)):
        path = os.path.join(payload, name)
        if not os.path.isfile(path) or not ARCHIVE_RE.search(name):
            continue
        if only is not None and os.path.abspath(path) not in only:
            continue

        label = STRIP_RE.sub("", name) or "archive"
        dest = os.path.join(payload, label + "_extracted")
        os.makedirs(dest, exist_ok=True)
        try:
            lower = name.lower()
            if lower.endswith(".zip"):
                extract_zip(path, dest)
            elif lower.endswith((".7z", ".rar")):
                extract_7z(path, dest)
            else:
                try:
                    extract_tar(path, dest)
                except (tarfile.TarError, EOFError):
                    decompress_single(path, dest, name)
            os.remove(path)
            print(f"[extract] {name} -> {os.path.basename(dest)}", flush=True)
        except Exception as exc:
            print(f"[extract] skipped {name}: {exc}", file=sys.stderr, flush=True)
            shutil.rmtree(dest, ignore_errors=True)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("payload", help="directory containing downloaded archives")
    ap.add_argument(
        "--only",
        help="file listing absolute paths of archives to extract (others are skipped)",
    )
    args = ap.parse_args()
    only = None
    if args.only:
        with open(args.only, "r", encoding="utf-8") as fh:
            only = {line.strip() for line in fh if line.strip()}
    main(args.payload, only)
