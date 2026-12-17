#!/usr/bin/env bash
# Compress a payload directory with maximum-ratio settings.
set -euo pipefail

PAYLOAD="${1:?usage: compress.sh <payload> <out> <format> <name> <threads> <stats>}"
OUT="${2:?missing out dir}"
FORMAT="${3:-xz}"
NAME="${4:-compressed}"
THREADS="${5:-1}"
STATS="${6:-}"

mkdir -p "$OUT"

case "$FORMAT" in
  xz)
    # -9e = extreme preset, best ratio. -T1 keeps single-block (best ratio).
    tar -cf - -C "$PAYLOAD" . | xz -9e -T"$THREADS" -c > "$OUT/$NAME.tar.xz"
    ;;
  zstd)
    # -22 --ultra = maximum ratio (slow, but smallest output).
    tar -cf - -C "$PAYLOAD" . | zstd -22 --ultra -q -c > "$OUT/$NAME.tar.zst"
    ;;
  gz)
    tar -cf - -C "$PAYLOAD" . | gzip -9 -c > "$OUT/$NAME.tar.gz"
    ;;
  bz2)
    tar -cf - -C "$PAYLOAD" . | bzip2 -9 -c > "$OUT/$NAME.tar.bz2"
    ;;
  7z)
    # LZMA2, ultra, 1 GiB dictionary (safe on GitHub's ~7 GB runner RAM).
    ( cd "$PAYLOAD" && 7z a -t7z -mx=9 -mfb=64 -md=1024m -ms=on -mhc=on -y "$OUT/$NAME.7z" . >/dev/null )
    ;;
  zip)
    ( cd "$PAYLOAD" && zip -9 -q -r "$OUT/$NAME.zip" . )
    ;;
  *)
    echo "Unsupported format: $FORMAT" >&2
    exit 1
    ;;
esac

ORIGINAL=$(du -sb "$PAYLOAD" | awk '{print $1}')
COMPRESSED=$(find "$OUT" -maxdepth 1 -type f -printf '%s\n' | awk '{s+=$1} END{print s+0}')

if [ -n "$STATS" ]; then
  printf 'ORIGINAL=%s\nCOMPRESSED=%s\n' "$ORIGINAL" "$COMPRESSED" > "$STATS"
fi
echo "original=$ORIGINAL compressed=$COMPRESSED"
