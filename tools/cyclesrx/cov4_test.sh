#!/usr/bin/env bash
# Приёмка COV4-ядра: поставить его в Blender, прогнать серию стабильности и
# сравнение с CPU, при желании — вернуть прежнее ядро.
#
#   bash tools/cyclesrx/cov4_test.sh            # поставить + проверить
#   bash tools/cyclesrx/cov4_test.sh --restore  # вернуть COV5-ядро
#
# Ключевой факт (см. docs/11 §12): драйверный HIP 5.7 валится на код-объектах
# COV5 у ядер с hidden-аргументами; COV4 того же ядра не валится.
set -u
cd "$(dirname "$0")/../.." || exit 1

BLENDER="${CYCLESRX_BLENDER:-C:/Program Files (x86)/Steam/steamapps/common/Blender}"
LIB="$BLENDER/5.3/scripts/addons_core/cycles/lib"
TARGET="$LIB/kernel_gfx803.fatbin.zst"
COV4=build/tmp/kernel_gfx803_cov4.fatbin.zst
COV5=build/tmp/kernel_gfx803_cov5_backup.zst

if [ ! -f "$COV5" ] && [ -f "$TARGET" ]; then
  cp "$TARGET" "$COV5"
  echo "сохранено текущее ядро: $COV5 ($(stat -c %s "$COV5") Б)"
fi

if [ "${1:-}" = "--restore" ]; then
  if [ -f "$COV5" ]; then
    cp "$COV5" "$TARGET"
    echo "возвращено прежнее ядро"
  else
    echo "нет $COV5"
  fi
  exit 0
fi

if [ ! -f "$COV4" ]; then
  echo "нет $COV4 — сначала соберите:"
  echo "  python tools/cyclesrx/make_cov4_sdk.py"
  echo "  set CYCLESRX_HIP_SDK=<...>\\build\\tmp\\rocm57_cov4"
  echo "  python tools/cyclesrx/build_kernel.py --blender \"$BLENDER\" \\"
  echo "         --out $COV4 --code-object-version=4"
  exit 2
fi

echo "=== ставлю COV4-ядро ($(stat -c %s "$COV4") Б) ==="
cp "$COV4" "$TARGET" || exit 3

export CYCLESRX_HIP_LOG=0
echo
echo "=== серия стабильности (n=12; ожидание: ~12/12 против прежних 6/12) ==="
bash tools/cyclesrx/test_stability.sh 12 2>&1 | tail -3

echo
echo "=== паритет с CPU на сцене из 12 функций ==="
bash tools/cyclesrx/verify_features_gpu.sh 6 2>&1 | tail -12
