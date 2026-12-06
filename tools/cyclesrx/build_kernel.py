#!/usr/bin/env python3
"""Build the gfx803 Cycles kernel from the sources shipped with Blender.

Blender's Windows build cannot JIT-compile Cycles kernels: it looks for a
precompiled `lib/kernel_<arch>.fatbin.zst` and fails if there is none. Upstream
ships kernels for RDNA and newer cards only, so gfx803 needs one built here,
from `<Blender>/<version>/scripts/addons_core/cycles/source`.

The command line below mirrors what Cycles itself passes to hipcc
(`device_impl.cpp::compile_kernel` plus `common_cflags`), including
`-amdgpu-early-inline-all=true`: without it the driver loads the module but
produces a black frame.

Usage:
  python build_kernel.py --blender "C:/Program Files/Blender Foundation/Blender 5.3"
  python build_kernel.py --source "C:/.../cycles/source" --out build/kernel_gfx803.fatbin.zst

Requirements:
  * HIP SDK 5.7.x with clang 17 (the last clang that knows gfx803);
  * tools/toolchain/hipcc (the wrapper in this repository);
  * an MSVC STL from Visual Studio 17.8 (see docs/building.md);
  * a zstd compressor: --zstd, $CYCLESRX_ZSTD, build/hip/bin/zstd_compress.exe,
    or `zstd` on PATH.
"""

import argparse
import os
import shutil
import subprocess
import sys
import time

ROOT = os.environ.get(
    "CYCLESRX_ROOT",
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
)
HIPCC = os.path.join(ROOT, "tools", "toolchain", "hipcc", "hipcc.py")


def find_source_from_blender(blender_dir):
    """Return <Blender>/<version>/scripts/addons_core/cycles/source, if present."""
    base = os.path.abspath(blender_dir)
    cands = []
    if os.path.isdir(os.path.join(base, "scripts", "addons_core", "cycles", "source")):
        cands.append(os.path.join(base, "scripts", "addons_core", "cycles", "source"))
    for ver in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        p = os.path.join(base, ver, "scripts", "addons_core", "cycles", "source")
        if os.path.isdir(p):
            cands.append(p)
    if os.path.isdir(os.path.join(base, "source", "kernel", "device", "hip")):
        cands.append(base)
    return cands[0] if cands else None


def find_zstd(explicit):
    cands = [
        explicit,
        os.environ.get("CYCLESRX_ZSTD"),
        os.path.join(ROOT, "build", "hip", "bin", "zstd_compress.exe"),
        shutil.which("zstd"),
    ]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def compress(zstd, raw, out):
    # Cycles' own zstd_compress.exe takes <in> <out>; the zstd CLI does not.
    if os.path.basename(zstd).lower().startswith("zstd_compress"):
        cmd = [zstd, raw, out]
    else:
        cmd = [zstd, "-19", "-f", raw, "-o", out]
    return subprocess.run(cmd)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--blender", help="Blender installation directory (where blender.exe lives)")
    ap.add_argument("--source", help="cycles/source directory (overrides --blender)")
    ap.add_argument("--arch", default="gfx803")
    ap.add_argument("--out", help="output .fatbin.zst")
    ap.add_argument("--zstd", help="path to zstd_compress.exe or zstd.exe")
    ap.add_argument("--keep-raw", action="store_true", help="keep the uncompressed fatbin")
    args = ap.parse_args(argv)

    src = args.source or (find_source_from_blender(args.blender) if args.blender else None)
    if not src or not os.path.isfile(os.path.join(src, "kernel", "device", "hip", "kernel.cpp")):
        sys.stderr.write("cycles/source with kernel/device/hip/kernel.cpp not found\n")
        return 2

    out = args.out or os.path.join(ROOT, "build", "tmp", "kernel_%s.fatbin.zst" % args.arch)
    raw = out[:-4] if out.endswith(".zst") else out + ".fatbin"
    os.makedirs(os.path.dirname(os.path.abspath(raw)), exist_ok=True)

    kernel_cpp = os.path.join(src, "kernel", "device", "hip", "kernel.cpp")
    cflags = [
        "python", HIPCC,
        "-Wno-parentheses-equality",
        "-Wno-unused-value",
        "-ffast-math",
        "-std=c++17",
        "--offload-arch=" + args.arch,
        "--genco",
        kernel_cpp,
        "-D", "CCL_NAMESPACE_BEGIN=",
        "-D", "CCL_NAMESPACE_END=",
        "-D", "HIPCC",
        "-D", "WITH_NANOVDB",
        "-I", src,
        "-o", raw,
    ]
    print("kernel: %s" % kernel_cpp)
    print("arch:   %s" % args.arch)
    t0 = time.time()
    proc = subprocess.run(cflags)
    if proc.returncode != 0:
        sys.stderr.write("kernel compilation failed (exit %d)\n" % proc.returncode)
        return proc.returncode
    print("compiled in %.1f s: %s (%d bytes)" % (time.time() - t0, raw, os.path.getsize(raw)))

    zstd = find_zstd(args.zstd)
    if not zstd:
        sys.stderr.write(
            "no zstd compressor found. Pass --zstd, set CYCLESRX_ZSTD, build Cycles\n"
            "(build/hip/bin/zstd_compress.exe) or install zstd and put it on PATH.\n")
        return 3
    proc = compress(zstd, raw, out)
    if proc.returncode != 0:
        sys.stderr.write("compression failed (exit %d)\n" % proc.returncode)
        return proc.returncode
    print("compressed: %s (%d bytes)" % (out, os.path.getsize(out)))
    if not args.keep_raw:
        try:
            os.remove(raw)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
