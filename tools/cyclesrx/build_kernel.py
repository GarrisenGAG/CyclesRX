#!/usr/bin/env python3
"""Сборка gfx803-ядра Cycles из исходников, поставленных с Blender.

Cycles в Windows-сборке Blender НЕ умеет JIT (в релизе лежат только
предкомпилированные `lib/kernel_<arch>.fatbin.zst`), поэтому для gfx803 нужно
самим собрать такой файл из `.../scripts/addons_core/cycles/source`.

Скрипт повторяет ровно ту командную строку, которой Cycles сам компилировал бы
ядро (`device_impl.cpp::compile_kernel` + `common_cflags`), и кладёт результат
рядом с остальными fatbin'ами.

Использование:
  python build_kernel.py --blender "C:/.../Blender"        # найти source сам
  python build_kernel.py --source "C:/.../cycles/source" --out build/kernel_gfx803.fatbin.zst
"""

import argparse
import os
import subprocess
import sys
import time

ROOT = os.environ.get("CYCLESRX_ROOT", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
HIPCC = os.path.join(ROOT, "tools", "toolchain", "hipcc", "hipcc.py")
ZSTD = os.path.join(ROOT, "build", "hip", "bin", "zstd_compress.exe")


def find_source_from_blender(blender_dir):
    # blender_dir: либо корень установки (где blender.exe), либо уже cycles/source
    cands = []
    base = os.path.abspath(blender_dir)
    if os.path.isdir(os.path.join(base, "scripts", "addons_core", "cycles", "source")):
        cands.append(os.path.join(base, "scripts", "addons_core", "cycles", "source"))
    for ver in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        p = os.path.join(base, ver, "scripts", "addons_core", "cycles", "source")
        if os.path.isdir(p):
            cands.append(p)
    if os.path.isdir(os.path.join(base, "source", "kernel", "device", "hip")):
        cands.append(base)
    return cands[0] if cands else None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--blender", help="каталог установки Blender (там, где blender.exe)")
    ap.add_argument("--source", help="каталог cycles/source (переопределяет --blender)")
    ap.add_argument("--arch", default="gfx803")
    ap.add_argument("--out", help="выходной .fatbin.zst")
    ap.add_argument("--keep-raw", action="store_true", help="не удалять несжатый fatbin")
    ap.add_argument("--code-object-version", type=int, default=0,
                    help="версия код-объекта (4 или 5); 0 — по умолчанию компилятора")
    ap.add_argument("--extra-flag", action="append", default=[],
                    help="дополнительный флаг clang (можно несколько)")
    args = ap.parse_args(argv)

    src = args.source or (find_source_from_blender(args.blender) if args.blender else None)
    if not src or not os.path.isfile(os.path.join(src, "kernel", "device", "hip", "kernel.cpp")):
        sys.stderr.write("Не найден каталог cycles/source с kernel/device/hip/kernel.cpp\n")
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
        "-Wno-parentheses-equality",
        "-Wno-unused-value",
        "-ffast-math",
        "-std=c++17",
        "-o", raw,
    ]
    if args.code_object_version:
        cflags += ["-mcode-object-version=%d" % args.code_object_version]
    for extra in args.extra_flag:
        cflags.append(extra)
    print("Ядро: %s" % kernel_cpp)
    print("Архитектура: %s" % args.arch)
    t0 = time.time()
    proc = subprocess.run(cflags)
    if proc.returncode != 0:
        sys.stderr.write("Компиляция ядра не удалась (код %d)\n" % proc.returncode)
        return proc.returncode
    print("Скомпилировано за %.1f с: %s (%d байт)" % (time.time() - t0, raw, os.path.getsize(raw)))

    if not os.path.isfile(ZSTD):
        sys.stderr.write("Не найден zstd_compress.exe: %s\n" % ZSTD)
        return 3
    # zstd_compress.exe <in> <out> — тот же тул, которым Cycles сжимает свои fatbin
    proc = subprocess.run([ZSTD, raw, out])
    if proc.returncode != 0:
        sys.stderr.write("Сжатие не удалось (код %d)\n" % proc.returncode)
        return proc.returncode
    print("Сжато: %s (%d байт)" % (out, os.path.getsize(out)))
    if not args.keep_raw:
        try:
            os.remove(raw)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
