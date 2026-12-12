#!/usr/bin/env python3
"""hipcc-compatible wrapper for building Cycles kernels for gfx803.

Cycles calls `hipcc <cflags> -I <src> --genco <kernel.cpp> -o <out> <common_cflags>`
and expects a file that hipModuleLoadData will accept.

What the wrapper does:
  * drops `--genco` (upstream clang 17 has no such option, it is a ROCm patch);
  * adds `-x hip --rocm-path=<HIP SDK> --cuda-device-only -c`;
  * supplies the STL from VS 17.8 (`-isystem`), because MSVC STL 14.52
    refuses to compile with clang 17 (error STL1000);
  * passes the remaining flags through as is.

The driver HIP runtime accepts the result of clang -c (clang offload bundle)
directly, verified with tools/exp-gfx803.
"""

import os
import shutil
import subprocess
import sys

ROOT = os.environ.get("CYCLESRX_ROOT", r"C:\Users\gxcea\Projects\Clang\CyclesRx")
SDK = os.environ.get("CYCLESRX_HIP_SDK", r"C:\Program Files\AMD\ROCm\5.7")
OLD_STL = os.path.join(ROOT, r"tools\third_party\msvc-stl-1438\stl\inc")


def main(argv):
    if any(a in ("--version", "-v") for a in argv):
        print("HIP version: 5.7.31541-0000000")
        print("clang version 17.0.0 (AMD ROCm 5.7.1)")
        return 0

    args = [a for a in argv if a != "--genco"]

    clang = os.path.join(SDK, "bin", "clang++.exe")
    if not os.path.isfile(clang):
        sys.stderr.write("hipcc-gfx803: clang++ not found in %s\n" % clang)
        return 1

    cmd = [clang, "-x", "hip", "--rocm-path=" + SDK, "--cuda-device-only", "-O2",
           "-mllvm", "-amdgpu-early-inline-all=true",
           "-mllvm", "-amdgpu-function-calls=false",
           "-isystem", OLD_STL, "-c"]
    cmd += args
    sys.stderr.write("hipcc-gfx803: %s\n" % " ".join(cmd[:8]))
    proc = subprocess.run(cmd)
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
