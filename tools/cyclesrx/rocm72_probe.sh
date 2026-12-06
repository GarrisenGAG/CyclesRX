#!/usr/bin/env bash
# Проверка «чужого» HIP-рантайма из rocm_sdk_core (wheel 7.2) — тест H5.
# Ничего не устанавливает: распаковывает DLL в build/tmp/rocm72/dll и грузит их
# из репродьюсера через --dll=... .
set -u
cd "$(dirname "$0")/../.." || exit 1
WHEEL=${WHEEL:-build/tmp/rocm72/rocm_core.whl}
OUTDIR=build/tmp/rocm72/dll

if [ ! -f "$WHEEL" ]; then
  echo "нет $WHEEL"
  exit 1
fi

echo "=== содержимое wheel (только dll/hip) ==="
python - "$WHEEL" "$OUTDIR" <<'PY'
import os
import sys
import zipfile

wheel, outdir = sys.argv[1], sys.argv[2]
z = zipfile.ZipFile(wheel)
names = z.namelist()
pick = [n for n in names if n.lower().endswith(".dll")]
print("всего dll в пакете: %d" % len(pick))
for n in pick[:40]:
    print("   ", n, z.getinfo(n).file_size)
os.makedirs(outdir, exist_ok=True)
got = 0
for n in pick:
    # кладём плоско: имя файла без каталогов
    base = os.path.basename(n)
    if base.lower().startswith(("amdhip64", "amd_comgr", "amd_smi", "hsa", "rocm")):
        with open(os.path.join(outdir, base), "wb") as f:
            f.write(z.read(n))
        got += 1
print("распаковано: %d" % got)
for f in sorted(os.listdir(outdir)):
    print("   %-28s %d" % (f, os.path.getsize(os.path.join(outdir, f))))
PY

DLL=""
for cand in amdhip64_7.dll amdhip64_6.dll amdhip64.dll; do
  if [ -f "$OUTDIR/$cand" ]; then DLL="$OUTDIR/$cand"; break; fi
done
if [ -z "$DLL" ]; then
  echo "в пакете нет amdhip64*.dll"
  exit 2
fi
echo "использую рантайм: $DLL"

echo
echo "=== 1. грузится ли рантайм и видит ли устройство (3 запуска репродьюсера) ==="
export PATH="$OUTDIR:$PATH"
python tools/cyclesrx/repro_run.py --runs 3 --elf=build/tmp/kernel_gfx803_elf.fatbin \
  --flags="--dll=$DLL --stage=load" 2>&1 | grep -E "итог|av |other|НЕ |функция|модуль" | head -6

echo
echo "=== 2. загружается ли наш gfx803 код-объект и запускается ли ядро (8 запусков) ==="
python tools/cyclesrx/repro_run.py --runs 8 --elf=build/tmp/kernel_gfx803_elf.fatbin \
  --flags="--dll=$DLL --strict" 2>&1 | grep -E "итог|av |other|падение" | head -5

echo
echo "=== 3. если запуски проходят — прогон полного рендера с этим рантаймом ==="
echo "   (вручную: set CYCLESRX_HIP_RUNTIME=$DLL и dist\\CyclesRX\\Render-Retry.cmd ...)"
