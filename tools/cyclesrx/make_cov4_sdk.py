#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Готовит копию HIP SDK, в которой биткод собран под COV4.

Зачем: драйверный HIP 5.7 на gfx803 ломается на код-объектах COV5 — ядра, у
которых в метаданных есть hidden-аргументы COV5, валят драйвер в
`amdhip64+0x3A8D72` (`release()` по испорченному указателю). Проверено
минимальным примером: COV5-ядро с hidden-аргументами — 7/8 падений, то же ядро
в COV4 (hidden-аргументов 7 вместо 15, kernarg 80 вместо 280) — 8/8 успехов.

Проблема: `clang++ -mcode-object-version=4` не работает, потому что
`amdgcn\\bitcode\\*.bc` в SDK собраны с module flag `amdgpu_code_object_version =
500` (COV5) и линковщик отказывается смешивать версии.

Решение: копируем `amdgcn/bitcode` в отдельный каталог, правим в каждом .bc флаг
500 → 400 через llvm-dis/llvm-as, и делаем «поддельный» корень SDK: `amdgcn` —
наш, `bin`/`include`/`lib` — junction'ы на настоящий SDK. Дальше сборка идёт с
`CYCLESRX_HIP_SDK=<этот каталог>` и `--code-object-version=4`.

Пример:
  python tools/cyclesrx/make_cov4_sdk.py
  set CYCLESRX_HIP_SDK=C:\\...\\build\\tmp\\rocm57_cov4
  python tools/cyclesrx/build_kernel.py --blender "C:\\...\\Blender" ^
         --out build\\tmp\\kernel_gfx803_cov4.fatbin.zst --code-object-version=4
"""

import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_SDK = r"C:\Program Files\AMD\ROCm\5.7"


def run(cmd):
    # Вывод инструментов Windows бывает в CP866/OEM, поэтому декодируем терпимо:
    # иначе subprocess падает на UnicodeDecodeError при print(stderr).
    return subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sdk", default=DEFAULT_SDK, help="настоящий HIP SDK")
    ap.add_argument("--out", default=os.path.join(ROOT, "build", "tmp", "rocm57_cov4"))
    args = ap.parse_args()

    sdk = args.sdk
    out = os.path.abspath(args.out)
    llvm_dis = os.path.join(sdk, "bin", "llvm-dis.exe")
    llvm_as = os.path.join(sdk, "bin", "llvm-as.exe")
    for tool in (llvm_dis, llvm_as):
        if not os.path.isfile(tool):
            print("нет %s" % tool)
            return 2

    src_bc = os.path.join(sdk, "amdgcn", "bitcode")
    dst_bc = os.path.join(out, "amdgcn", "bitcode")
    if os.path.isdir(dst_bc):
        shutil.rmtree(dst_bc)
    os.makedirs(os.path.dirname(dst_bc), exist_ok=True)
    shutil.copytree(src_bc, dst_bc)

    patched = 0
    skipped = 0
    for name in sorted(os.listdir(dst_bc)):
        if not name.endswith(".bc"):
            continue
        path = os.path.join(dst_bc, name)
        ll = path + ".ll"
        r = run([llvm_dis, path, "-o", ll])
        if r.returncode != 0:
            skipped += 1
            continue
        text = open(ll, "r", encoding="utf-8", errors="replace").read()
        if '!"amdgpu_code_object_version", i32 500' not in text:
            os.remove(ll)
            skipped += 1
            continue
        text = text.replace('!"amdgpu_code_object_version", i32 500',
                            '!"amdgpu_code_object_version", i32 400')
        open(ll, "w", encoding="utf-8").write(text)
        r = run([llvm_as, ll, "-o", path])
        os.remove(ll)
        if r.returncode != 0:
            print("  не удалось вернуть в биткод: %s (%s)" % (name, r.stderr.strip()[:120]))
            skipped += 1
            continue
        patched += 1

    print("биткод: пропатчено %d, пропущено %d" % (patched, skipped))

    # junction'ы на настоящий SDK (Windows): bin, include, lib
    for sub in ("bin", "include", "lib"):
        link = os.path.join(out, sub)
        target = os.path.join(sdk, sub)
        if os.path.exists(link) or os.path.islink(link):
            run(["cmd", "/c", "rmdir", link])
        r = run(["cmd", "/c", "mklink", "/J", link, target])
        if r.returncode != 0:
            # запасной вариант через PowerShell
            ps = ("New-Item -ItemType Junction -Path '%s' -Target '%s' | Out-Null"
                  % (link.replace("'", "''"), target.replace("'", "''")))
            r = run(["powershell", "-NoProfile", "-Command", ps])
            if r.returncode != 0:
                print("  junction %s не создан: %s" % (sub, r.stderr.strip()[:120]))

    print("готово: %s" % out)
    print("дальше: set CYCLESRX_HIP_SDK=%s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
