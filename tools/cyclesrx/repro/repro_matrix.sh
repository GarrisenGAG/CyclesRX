#!/usr/bin/env bash
# Матрица на минимальном репродьюсере: ищем, что снимает падение.
# Каждая серия — отдельные процессы repro_prefix.exe (1 запуск ядра на процесс).
set -u
cd "$(dirname "$0")/../../.." || exit 1
OUT=${OUT:-build/tmp/repro_matrix.txt}
N=${N:-12}
: > "$OUT"

run() {
  local title="$1"; shift
  echo "########## $title" | tee -a "$OUT"
  python tools/cyclesrx/repro_run.py --runs "$N" "$@" 2>&1 | tee -a "$OUT" | grep -E "итог|av|other|падение" | head -5
  echo | tee -a "$OUT"
}

run "базовая линия (запуск сразу после загрузки модуля)" --flags="" 
run "пауза 50 мс перед запуском"        --flags="--sleep=50"
run "пауза 200 мс перед запуском"       --flags="--sleep=200"
run "пауза 1000 мс перед запуском"      --flags="--sleep=1000"
run "сначала получить все 78 функций"   --flags="--funcs=all"
run "первым запускать integrator_reset" --flags="--first=kernel_gpu_integrator_reset"
run "перехват AV и повтор (retry=3)"    --flags="--retry=3"
run "extra 20 байт (упакованный kernarg)" --flags="--extra=20"
run "extra 24 байта (с паддингом)"      --flags="--extra=24"
run "extra 32 байта (с паддингом)"      --flags="--extra=32"
run "env HIP_LAUNCH_BLOCKING=1"         --env HIP_LAUNCH_BLOCKING=1
run "env HIP_ENABLE_DEFERRED_LOADING=0" --env HIP_ENABLE_DEFERRED_LOADING=0
run "env AMD_DIRECT_DISPATCH=0"         --env AMD_DIRECT_DISPATCH=0
run "env HIP_FORCE_DEV_KERNARG=1"       --env HIP_FORCE_DEV_KERNARG=1

echo "=== готово: $OUT ==="
