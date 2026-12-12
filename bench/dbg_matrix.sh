#!/usr/bin/env bash
# Матрица диагностических режимов ядра (transparent_max_bounces 30..34):
#   30 — сток, 31 — фиксированная visibility, 33 — «никогда не перекрыто»,
#   34 — принудительный transparent-путь.
# Сравнивает долю чёрных пикселей с CPU-эталоном.
set -u
cd "$(dirname "$0")/../.." || exit 1
BL="${CYCLESRX_BLENDER:-C:/Program Files (x86)/Steam/steamapps/common/Blender}/blender.exe"
R="$(pwd)/bench"
Z="${1:-5}"

for tmb in 30 31 33 34; do
  PROBE_TMB=$tmb "$BL" -b --factory-startup --python bench/probe4.py -- GPU "$R/dbg_${tmb}.png" "$Z" >/dev/null 2>&1
done

"$BL" -b --factory-startup --python bench/rx_pngstat.py -- \
  "$R/dbg_30.png" "$R/dbg_31.png" "$R/dbg_33.png" "$R/dbg_34.png" \
  "$R/rx_p4_${Z}_cpu.png" 2>&1 | grep STAT
