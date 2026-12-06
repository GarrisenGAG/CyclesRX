#!/usr/bin/env bash
# Стабильность рендера Cycles на gfx803 через Blender: N запусков подряд.
#
#   bash tools/cyclesrx/test_stability.sh [N]
#
# Окружение: CYCLESRX_BLENDER (каталог Blender), CYCLESRX_HIP_* (настройки шима).
# Считает, сколько запусков дошло до картинки, сколько упало в драйвере.
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
N="${1:-8}"
BLENDER_DIR="${CYCLESRX_BLENDER:-C:/Program Files (x86)/Steam/steamapps/common/Blender}"
BLENDER_EXE="$BLENDER_DIR/blender.exe"
OUTDIR="$ROOT/build/tmp/stab"
mkdir -p "$OUTDIR"
SELFTEST="$(cygpath -w "$HERE/selftest.py" 2>/dev/null || echo "$HERE/selftest.py")"

if [ ! -x "$BLENDER_EXE" ]; then
  echo "не найден blender.exe: $BLENDER_EXE"
  exit 2
fi

export CYCLESRX_SELFTEST_SAMPLES="${CYCLESRX_SELFTEST_SAMPLES:-16}"
ok=0
fail=0
crash=0
times=""
start_all=$(date +%s)

for i in $(seq 1 "$N"); do
  out="$OUTDIR/run_${i}.png"
  log="$OUTDIR/run_${i}.log"
  rm -f "$out"
  start=$(date +%s)
  CYCLESRX_SELFTEST_OUT="$(cygpath -w "$out" 2>/dev/null || echo "$out")" \
    "timeout" 240 "$BLENDER_EXE" -b --factory-startup --python "$SELFTEST" >"$log" 2>&1
  rc=$?
  took=$(( $(date +%s) - start ))
  times="$times $took"
  if grep -q "CYCLESRX_RESULT: OK" "$log"; then
    ok=$((ok+1))
    printf '  %2d: OK   %3d c  %s\n' "$i" "$took" "$(grep -o 'CYCLESRX_RESULT: OK.*' "$log" | head -1)"
  else
    if grep -q "EXCEPTION_ACCESS_VIOLATION" "$log"; then
      crash=$((crash+1))
      printf '  %2d: CRASH %2d c (драйвер) — %s\n' "$i" "$took" \
        "$(grep -m1 'Module  :' "$log" | tr -d '\r')"
    else
      fail=$((fail+1))
      printf '  %2d: FAIL  %3d c (rc=%d) — %s\n' "$i" "$took" "$rc" \
        "$(grep -m1 'CYCLESRX_RESULT' "$log" | tr -d '\r')"
    fi
  fi
done

total=$(( $(date +%s) - start_all ))
echo "---"
echo "конфигурация: COMPAT=${CYCLESRX_HIP_COMPAT:-1} SERIALIZE=${CYCLESRX_HIP_SERIALIZE:-0} SINGLE_STREAM=${CYCLESRX_HIP_SINGLE_STREAM:-0} NO_HOSTMAP=${CYCLESRX_HIP_NO_HOSTMAP:-0}"
echo "итог: ok=$ok crash=$crash fail=$fail из $N, суммарно ${total} c, попытки:${times}"
[ "$crash" -eq 0 ] && [ "$fail" -eq 0 ] && exit 0 || exit 1
