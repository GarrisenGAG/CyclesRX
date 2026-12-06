#!/usr/bin/env python3
"""hipcc-compatible wrapper used to build Cycles kernels for gfx803.

Cycles invokes `hipcc <cflags> -I <src> --genco <kernel.cpp> -o <out>` and
expects a file that hipModuleLoadData accepts.

What the wrapper does:
  * drops `--genco` (upstream clang 17 has no such flag; it is a ROCm patch);
  * adds `-x hip --rocm-path=<HIP SDK> --cuda-device-only -c`;
  * points the compiler at an older MSVC STL (`-isystem`), because the STL in
    VS 2022 17.10+ (14.4x) refuses to compile with clang 17 (error STL1000);
  * passes everything else through unchanged.

The clang -c output (a clang offload bundle) is accepted by the driver HIP
runtime directly.
"""

import os
import subprocess
import sys

ROOT = os.environ.get(
    "CYCLESRX_ROOT",
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))),
)
SDK = os.environ.get("CYCLESRX_HIP_SDK", r"C:\Program Files\AMD\ROCm\5.7")
OLD_STL = os.environ.get(
    "CYCLESRX_STL", os.path.join(ROOT, "tools", "third_party", "msvc-stl-1438", "stl", "inc")
)


def main(argv):
    if any(a in ("--version", "-v") for a in argv):
        print("HIP version: 5.7.31541-0000000")
        print("clang version 17.0.0 (AMD ROCm 5.7.1)")
        return 0

    args = [a for a in argv if a != "--genco"]

    clang = os.path.join(SDK, "bin", "clang++.exe")
    if not os.path.isfile(clang):
        sys.stderr.write("hipcc-gfx803: clang++ not found at %s\n" % clang)
        return 1

    cmd = [clang, "-x", "hip", "--rocm-path=" + SDK, "--cuda-device-only", "-O2",
           "-mllvm", "-amdgpu-early-inline-all=true",
           "-mllvm", "-amdgpu-function-calls=false"]
    if os.path.isdir(OLD_STL):
        cmd += ["-isystem", OLD_STL]
    else:
        sys.stderr.write(
            "hipcc-gfx803: warning: MSVC STL not found at %s; clang 17 will "
            "probably fail with STL1000. Set CYCLESRX_STL to a VS 17.8 STL.\n" % OLD_STL)
    cmd += ["-c"]
    cmd += args
    sys.stderr.write("hipcc-gfx803: %s\n" % " ".join(cmd[:8]))
    proc = subprocess.run(cmd)
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
