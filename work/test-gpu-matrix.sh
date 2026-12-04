#!/usr/bin/env bash
# Полная проверка GPU-рендера всех тестовых сцен CyclesRX (gfx803/HIP).
# Для каждой сцены — до 8 попыток (падения драйвера), затем отчёт.
set -u
cd "$(dirname "$0")/.."
EXE='build\hip\bin\cycles.exe'
OUT="build/tmp/matrix"
mkdir -p "$OUT"
SCENES="scene_cube_surface scene_monkey_flat scene_cube_sky_hosek_wilkie scene_cube_sky_preetham scene_caustics scene_sphere_bump scene_cube_volume scene_world_volume scene_osl_stripes"
pass=0; fail=0
for s in $SCENES; do
  ok=0
  for i in 1 2 3 4 5 6 7 8; do
    rm -f "$OUT/$s.png"
    t0=$(date +%s%N)
    MSYS2_ARG_CONV_EXCL='*' cmd.exe /c "call work\\env.bat >nul && $EXE --device HIP --samples 8 --width 160 --height 100 --log-level error --output build/tmp/matrix/$s.png work/cycles/examples/$s.xml > build/tmp/matrix/$s.log 2>&1"
    t1=$(date +%s%N); ms=$(( (t1-t0)/1000000 ))
    if [ -f "$OUT/$s.png" ]; then
      echo "OK   $s attempt=$i ms=$ms size=$(stat -c %s "$OUT/$s.png")"
      ok=1; pass=$((pass+1)); break
    fi
  done
  if [ $ok -eq 0 ]; then echo "FAIL $s (8 attempts)"; fail=$((fail+1)); fi
done
echo "SUMMARY pass=$pass fail=$fail"
