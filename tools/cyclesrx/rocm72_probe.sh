#!/usr/bin/env bash
# Check of a "foreign" HIP runtime from rocm_sdk_core (wheel 7.2), test H5.
# Installs nothing: unpacks the DLLs into build/tmp/rocm72/dll and loads them
# from the reproducer via --dll=... .
set -u
cd "$(dirname "$0")/../.." || exit 1
WHEEL=${WHEEL:-build/tmp/rocm72/rocm_core.whl}
OUTDIR=build/tmp/rocm72/dll

if [ ! -f "$WHEEL" ]; then
  echo "missing $WHEEL"
  exit 1
fi

echo "=== wheel contents (dll/hip only) ==="
python - "$WHEEL" "$OUTDIR" <<'PY'
import os
import sys
import zipfile

wheel, outdir = sys.argv[1], sys.argv[2]
z = zipfile.ZipFile(wheel)
names = z.namelist()
pick = [n for n in names if n.lower().endswith(".dll")]
print("dll entries in the package: %d" % len(pick))
for n in pick[:40]:
    print("   ", n, z.getinfo(n).file_size)
os.makedirs(outdir, exist_ok=True)
got = 0
for n in pick:
    # unpack flat: file name without directories
    base = os.path.basename(n)
    if base.lower().startswith(("amdhip64", "amd_comgr", "amd_smi", "hsa", "rocm")):
        with open(os.path.join(outdir, base), "wb") as f:
            f.write(z.read(n))
        got += 1
print("unpacked: %d" % got)
for f in sorted(os.listdir(outdir)):
    print("   %-28s %d" % (f, os.path.getsize(os.path.join(outdir, f))))
PY

DLL=""
for cand in amdhip64_7.dll amdhip64_6.dll amdhip64.dll; do
  if [ -f "$OUTDIR/$cand" ]; then DLL="$OUTDIR/$cand"; break; fi
done
if [ -z "$DLL" ]; then
  echo "no amdhip64*.dll in the package"
  exit 2
fi
echo "using runtime: $DLL"

echo
echo "=== 1. does the runtime load and see the device (3 reproducer runs) ==="
export PATH="$OUTDIR:$PATH"
python tools/cyclesrx/repro_run.py --runs 3 --elf=build/tmp/kernel_gfx803_elf.fatbin \
  --flags="--dll=$DLL --stage=load" 2>&1 | grep -E "total|av |other|NO SYMBOL|NOT LOADED|function|module" | head -6

echo
echo "=== 2. does our gfx803 code object load and the kernel run (8 runs) ==="
python tools/cyclesrx/repro_run.py --runs 8 --elf=build/tmp/kernel_gfx803_elf.fatbin \
  --flags="--dll=$DLL --strict" 2>&1 | grep -E "total|av |other|crash" | head -5

echo
echo "=== 3. if the runs pass, a full render with this runtime ==="
echo "   (manually: set CYCLESRX_HIP_RUNTIME=$DLL and dist\\CyclesRX\\Render-Retry.cmd ...)"
