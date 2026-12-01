#!/usr/bin/env python3
"""hipcc-совместимая обёртка для сборки ядер Cycles под gfx803.

Cycles зовёт `hipcc <cflags> -I <src> --genco <kernel.cpp> -o <out> <common_cflags>`
и ожидает на выходе файл, который примет hipModuleLoadData.

Что делает обёртка:
  * выкидывает `--genco` (в апстрим-clang 17 такой опции нет, это патч ROCm);
  * добавляет `-x hip --rocm-path=<HIP SDK> --cuda-device-only -c`;
  * подкладывает STL от VS 17.8 (`-isystem`), потому что MSVC STL 14.52
    отказывается компилироваться clang'ом 17 (error STL1000);
  * прокидывает остальные флаги как есть.

Результат clang -c (clang offload bundle) драйверный HIP-рантайм принимает
напрямую — проверено tools/exp-gfx803.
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
        sys.stderr.write("hipcc-gfx803: clang++ не найден в %s\n" % clang)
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
