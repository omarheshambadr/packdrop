#!/usr/bin/env bash
# استعادة أرشيف ضغطه الـ workflow: تجميع الأجزاء + تحقق SHA256 + فك الضغط.
# الاستخدام: bash restore.sh [مجلد يحتوي الملفات]  (الافتراضي: المجلد الحالي)
set -euo pipefail

DIR="${1:-.}"
cd "$DIR"

echo "==> [1/4] تجميع الأجزاء (إن وُجدت)"
shopt -s nullglob
declare -A SEEN=()
for part in *.part.*; do
  base="${part%.part.*}"
  if [ -z "${SEEN[$base]+x}" ]; then
    SEEN[$base]=1
    echo "  cat ${base}.part.* > ${base}"
    cat "${base}".part.* > "$base"
  fi
done

echo "==> [2/4] التحقق من SHA256"
if [ -f SHA256SUMS.txt ]; then
  sha256sum -c SHA256SUMS.txt
fi
if [ -f ORIGINAL_SHA256.txt ]; then
  sha256sum -c ORIGINAL_SHA256.txt
fi

echo "==> [3/4] فك الضغط"
FOUND=0
for f in *; do
  [ -f "$f" ] || continue
  case "$f" in
    *.tar.xz|*.tar.zst|*.tar.gz|*.tar.bz2|*.7z|*.zip)
      dest="${f%%.*}_restored"
      mkdir -p "$dest"
      echo "  $f -> $dest/"
      case "$f" in
        *.tar.xz)  tar -xJf "$f" -C "$dest" ;;
        *.tar.zst) tar --zstd -xf "$f" -C "$dest" ;;
        *.tar.gz)  tar -xzf "$f" -C "$dest" ;;
        *.tar.bz2) tar -xjf "$f" -C "$dest" ;;
        *.7z)      7z x -y -o"$dest" "$f" >/dev/null ;;
        *.zip)     unzip -o -q "$f" -d "$dest" ;;
      esac
      FOUND=1
      ;;
  esac
done

if [ "$FOUND" -eq 0 ]; then
  echo "  لا توجد أرشيفات لفكها في هذا المجلد." >&2
  exit 1
fi

echo "==> [4/4] تم ✅"
echo "الملفات المستخرجة داخل: ./*_restored/"
