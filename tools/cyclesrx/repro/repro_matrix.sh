#!/usr/bin/env bash
# Matrix on the minimal reproducer: find what removes the crash.
# Each series uses separate repro_prefix.exe processes (1 kernel launch per process).
set -u
cd "$(dirname "$0")/../../.." || exit 1
OUT=${OUT:-build/tmp/repro_matrix.txt}
N=${N:-12}
: > "$OUT"

run() {
  local title="$1"; shift
  echo "########## $title" | tee -a "$OUT"
  python tools/cyclesrx/repro_run.py --runs "$N" "$@" 2>&1 | tee -a "$OUT" | grep -E "total|av|other|crash" | head -5
  echo | tee -a "$OUT"
}

run "baseline (launch right after module load)" --flags="" 
run "50 ms pause before launch"                 --flags="--sleep=50"
run "200 ms pause before launch"                --flags="--sleep=200"
run "1000 ms pause before launch"               --flags="--sleep=1000"
run "get all 78 functions first"                --flags="--funcs=all"
run "launch integrator_reset first"             --flags="--first=kernel_gpu_integrator_reset"
run "AV interception and retry (retry=3)"       --flags="--retry=3"
run "extra 20 bytes (packed kernarg)"           --flags="--extra=20"
run "extra 24 bytes (with padding)"             --flags="--extra=24"
run "extra 32 bytes (with padding)"             --flags="--extra=32"
run "env HIP_LAUNCH_BLOCKING=1"         --env HIP_LAUNCH_BLOCKING=1
run "env HIP_ENABLE_DEFERRED_LOADING=0" --env HIP_ENABLE_DEFERRED_LOADING=0
run "env AMD_DIRECT_DISPATCH=0"         --env AMD_DIRECT_DISPATCH=0
run "env HIP_FORCE_DEV_KERNARG=1"       --env HIP_FORCE_DEV_KERNARG=1

echo "=== done: $OUT ==="
