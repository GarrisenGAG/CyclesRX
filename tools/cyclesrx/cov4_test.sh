#!/usr/bin/env bash
# COV4 kernel acceptance: install it into Blender, run the stability series and
# the CPU comparison, and optionally restore the previous kernel.
#
#   bash tools/cyclesrx/cov4_test.sh            # install + verify
#   bash tools/cyclesrx/cov4_test.sh --restore  # restore the COV5 kernel
#
# Main point (see docs/11 §12): the driver HIP 5.7 crashes on COV5 code objects
# for kernels with hidden arguments; COV4 of the same kernel does not crash.
set -u
cd "$(dirname "$0")/../.." || exit 1

BLENDER="${CYCLESRX_BLENDER:-C:/Program Files (x86)/Steam/steamapps/common/Blender}"
LIB="$BLENDER/5.3/scripts/addons_core/cycles/lib"
TARGET="$LIB/kernel_gfx803.fatbin.zst"
COV4=build/tmp/kernel_gfx803_cov4.fatbin.zst
COV5=build/tmp/kernel_gfx803_cov5_backup.zst

if [ ! -f "$COV5" ] && [ -f "$TARGET" ]; then
  cp "$TARGET" "$COV5"
  echo "saved the current kernel: $COV5 ($(stat -c %s "$COV5") B)"
fi

if [ "${1:-}" = "--restore" ]; then
  if [ -f "$COV5" ]; then
    cp "$COV5" "$TARGET"
    echo "restored the previous kernel"
  else
    echo "missing $COV5"
  fi
  exit 0
fi

if [ ! -f "$COV4" ]; then
  echo "missing $COV4, build it first:"
  echo "  python tools/cyclesrx/make_cov4_sdk.py"
  echo "  set CYCLESRX_HIP_SDK=<...>\\build\\tmp\\rocm57_cov4"
  echo "  python tools/cyclesrx/build_kernel.py --blender \"$BLENDER\" \\"
  echo "         --out $COV4 --code-object-version=4"
  exit 2
fi

echo "=== installing the COV4 kernel ($(stat -c %s "$COV4") B) ==="
cp "$COV4" "$TARGET" || exit 3

export CYCLESRX_HIP_LOG=0
echo
echo "=== stability series (n=12; expected: ~12/12 vs the previous 6/12) ==="
bash tools/cyclesrx/test_stability.sh 12 2>&1 | tail -3

echo
echo "=== CPU parity on the 12-feature scene ==="
bash tools/cyclesrx/verify_features_gpu.sh 6 2>&1 | tail -12
