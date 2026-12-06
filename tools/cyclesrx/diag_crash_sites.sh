#!/usr/bin/env bash
# Сбор точек падения драйвера: смещение RIP в amdhip64.dll и адрес записи.
#
#   bash tools/cyclesrx/diag_crash_sites.sh [N]
#
# Для каждого запуска берёт базу модуля из журнала шима (нужен CYCLESRX_HIP_LOG>=1)
# и адрес исключения из blender.crash.txt, считает смещение и печатает сводку.
# Одинаковое смещение = один и тот же код-путь; разные = порча памяти.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
N="${1:-8}"
B="${CYCLESRX_BLENDER:-C:/Program Files (x86)/Steam/steamapps/common/Blender}/blender.exe"
SCRIPT="$(cygpath -w "$HERE/selftest.py")"
SLOG="$TEMP/cyclesrx-hip.log"
CLOG="$TEMP/blender.crash.txt"
OUT="$ROOT/build/tmp/crashsite"
mkdir -p "$OUT"

echo "смещение_RIP | адрес_записи | CPU-поток | модуль"
for i in $(seq 1 "$N"); do
  rm -f "$SLOG" "$OUT/run.png"
  CYCLESRX_HIP_LOG=1 CYCLESRX_SELFTEST_SAMPLES=16 \
  CYCLESRX_SELFTEST_OUT="$(cygpath -w "$OUT/run.png")" \
    timeout 200 "$B" -b --factory-startup --python "$SCRIPT" >"$OUT/run_$i.log" 2>&1
  if grep -q "CYCLESRX_RESULT: OK" "$OUT/run_$i.log"; then
    echo "  (попытка $i: OK)"
    continue
  fi
  base=$(grep -a "init: amdhip64.dll=0x" "$SLOG" | head -1 | sed 's/.*amdhip64.dll=0x\([0-9A-Fa-f]*\).*/\1/')
  addr=$(grep -a "Exception Address" "$OUT/run_$i.log" "$CLOG" 2>/dev/null | head -1 | sed 's/.*: *0x\([0-9A-Fa-f]*\).*/\1/')
  wr=$(grep -a -A3 "Exception Parameters" "$CLOG" 2>/dev/null | grep -a "Parameters\[1\]" | head -1 | sed 's/.*0x\([0-9A-Fa-f]*\).*/\1/')
  tid=$(grep -a -A2 "Exception Record" "$CLOG" 2>/dev/null | grep -a "Thread" | head -1)
  if [ -n "$base" ] && [ -n "$addr" ]; then
    off=$(python -c "print('%#x' % (int('$addr',16) - int('$base',16)))")
  else
    off="?"
  fi
  echo "  попытка $i: RIP+$off | write=0x${wr:-?} | $tid"
done