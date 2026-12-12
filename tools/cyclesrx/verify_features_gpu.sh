#!/usr/bin/env bash
# GPU check of the Cycles feature set with retries (crashes are possible only if the
# release() hook was not installed, see %TEMP%\cyclesrx-hook.status).
#
#   bash tools/cyclesrx/verify_features_gpu.sh [attempts]
#
# Compares the result with the CPU reference (build/tmp/feat_cpu.png) if present.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
N="${1:-6}"
B="${CYCLESRX_BLENDER:-C:/Program Files (x86)/Steam/steamapps/common/Blender}/blender.exe"
SCRIPT="$(cygpath -w "$HERE/verify_features.py")"
OUT_DIR="$ROOT/build/tmp/features"
mkdir -p "$OUT_DIR"
REF="$ROOT/build/tmp/feat_cpu.png"

export CYCLESRX_FEAT_X="${CYCLESRX_FEAT_X:-320}"
export CYCLESRX_FEAT_Y="${CYCLESRX_FEAT_Y:-200}"
export CYCLESRX_FEAT_SAMPLES="${CYCLESRX_FEAT_SAMPLES:-32}"

ok=0
for i in $(seq 1 "$N"); do
  log="$OUT_DIR/run_$i.log"
  out="$OUT_DIR/gpu_$i.png"
  rm -f "$out"
  CYCLESRX_FEAT_OUT="$(cygpath -w "$out")" \
  CYCLESRX_FEAT_COMPARE="$( [ -f "$REF" ] && cygpath -w "$REF" || echo '' )" \
    timeout 300 "$B" -b --factory-startup --python "$SCRIPT" >"$log" 2>&1
  if grep -q "CYCLESRX_RESULT: OK" "$log"; then
    ok=$((ok+1))
    echo "attempt $i: OK"
    grep -a "CYCLESRX_FEATURE\|CYCLESRX_FEATURES\|CYCLESRX_BENCH\|CYCLESRX_COMPARE\|CYCLESRX_RESULT" "$log"
    echo "image: $out"
    exit 0
  fi
  if grep -q "EXCEPTION_ACCESS_VIOLATION" "$log"; then
    echo "attempt $i: driver crash (check the release() hook status)"
  else
    echo "attempt $i: FAIL"
    grep -a "CYCLESRX_RESULT\|Error\|Traceback" "$log" | head -5
  fi
done
echo "failed after $N attempts"
exit 1