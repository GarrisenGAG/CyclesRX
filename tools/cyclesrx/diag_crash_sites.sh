#!/usr/bin/env bash
# Collect driver crash sites: the RIP offset in amdhip64.dll and the write address.
#
#   bash tools/cyclesrx/diag_crash_sites.sh [N]
#
# For each run it takes the module base from the shim log (needs CYCLESRX_HIP_LOG>=1)
# and the exception address from blender.crash.txt, computes the offset, prints a summary.
# Same offset = same code path; different offsets = memory corruption.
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

echo "RIP_offset | write_address | CPU_thread | module"
for i in $(seq 1 "$N"); do
  rm -f "$SLOG" "$OUT/run.png"
  CYCLESRX_HIP_LOG=2 CYCLESRX_SELFTEST_SAMPLES=16 \
  CYCLESRX_SELFTEST_OUT="$(cygpath -w "$OUT/run.png")" \
    timeout 200 "$B" -b --factory-startup --python "$SCRIPT" >"$OUT/run_$i.log" 2>&1
  if grep -q "CYCLESRX_RESULT: OK" "$OUT/run_$i.log"; then
    cp "$SLOG" "$OUT/shim_ok_$i.log" 2>/dev/null
    n=$(grep -ac "launch " "$SLOG" 2>/dev/null)
    pre=$(grep -ac "launch kernel_gpu_prefix_sum" "$SLOG" 2>/dev/null)
    echo "  (attempt $i: OK; launches=$n, prefix_sum=$pre)"
    continue
  fi
  cp "$SLOG" "$OUT/shim_$i.log" 2>/dev/null
  base=$(grep -a "init: amdhip64.dll=0x" "$SLOG" | head -1 | sed 's/.*amdhip64.dll=0x\([0-9A-Fa-f]*\).*/\1/')
  addr=$(grep -a "Exception Address" "$OUT/run_$i.log" "$CLOG" 2>/dev/null | head -1 | sed 's/.*: *0x\([0-9A-Fa-f]*\).*/\1/')
  wr=$(grep -a -A3 "Exception Parameters" "$CLOG" 2>/dev/null | grep -a "Parameters\[1\]" | head -1 | sed 's/.*0x\([0-9A-Fa-f]*\).*/\1/')
  tid=$(grep -a -A2 "Exception Record" "$CLOG" 2>/dev/null | grep -a "Thread" | head -1)
  if [ -n "$base" ] && [ -n "$addr" ]; then
    off=$(python -c "print('%#x' % (int('$addr',16) - int('$base',16)))")
  else
    off="?"
  fi
  nlaunch=$(grep -ac "launch " "$SLOG" 2>/dev/null)
  last=$(grep -a "launch " "$SLOG" 2>/dev/null | tail -1 | sed 's/.*launch //; s/ f=.*//')
  lastgrid=$(grep -a "launch " "$SLOG" 2>/dev/null | tail -1 | sed 's/.*grid=//; s/ stream.*//')
  echo "  attempt $i: RIP+$off | write=0x${wr:-?} | launches before crash=$nlaunch | last=$last grid=$lastgrid"
done