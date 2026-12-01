#!/usr/bin/env bash
# Скачивает официальные исходники и проверяет контрольные суммы.
# Идемпотентен: уже скачанное не перекачивает (проверяет по md5-файлу).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p source/upstream reference/upstream

fetch_md5() { # url expected_md5 dest
  local url="$1" want="$2" dest="$3"
  if [ -f "$dest" ] && [ "$(md5sum "$dest" | cut -d' ' -f1)" = "$want" ]; then
    echo "  [ok]   $dest"
    return
  fi
  echo "  [get]  $url"
  curl -fSL --retry 3 -o "$dest" "$url"
  local got
  got="$(md5sum "$dest" | cut -d' ' -f1)"
  if [ "$got" != "$want" ]; then
    echo "  [!] md5 mismatch: got $got want $want" >&2
    exit 1
  fi
  echo "  [ok]   $dest"
}

echo "== Blender 5.3.0 (официальный релиз) =="
fetch_md5 "https://download.blender.org/source/blender-5.3.0.tar.xz" \
          "981f210e8d38a89df03a9def9cbc8ddf" \
          "source/upstream/blender-5.3.0.tar.xz"

echo "== Blender 2.93.18 (референс: последний Cycles с OpenCL) =="
fetch_md5 "https://download.blender.org/source/blender-2.93.18.tar.xz" \
          "909715f19191be91cebf20b2462a8d6d" \
          "reference/upstream/blender-2.93.18.tar.xz"

echo "== Cycles standalone v5.3.0 (тег blender/cycles) =="
if [ ! -f source/upstream/cycles-v5.3.0.tar.gz ]; then
  curl -fSL --retry 3 -o source/upstream/cycles-v5.3.0.tar.gz \
    "https://github.com/blender/cycles/archive/refs/tags/v5.3.0.tar.gz"
fi
TAG_SHA="$(git ls-remote https://github.com/blender/cycles 'refs/tags/v5.3.0' | cut -f1)"
echo "  tag v5.3.0 -> ${TAG_SHA:-<не удалось получить>} (ожидается b3f6262640f1a2f2d10b55b6ffccbf310ce0f981)"

echo
echo "Готово. Распаковка:"
echo "  tar -xJf source/upstream/blender-5.3.0.tar.xz blender-5.3.0/intern/cycles"
echo "  tar -xzf source/upstream/cycles-v5.3.0.tar.gz"
