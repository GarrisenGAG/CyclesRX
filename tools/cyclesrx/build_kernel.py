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

Рядом с результатом пишется <out>.meta.json (версия Blender, каталог версии,
архитектура, время сборки, статистика исходников) — по нему установщик
проверяет, что ядро собрано для той же версии Blender (docs/12 §8).
"""

import argparse
import ctypes
import datetime
import json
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


def find_blender_exe(blender_dir):
    """Путь к blender.exe по каталогу установки.

    Принимает корень установки, каталог версии (<Blender>/5.3) или сам .exe:
    в установке Blender под Windows exe лежит в корне, а исходники — в <версия>/.
    """
    if not blender_dir:
        return None
    base = os.path.abspath(blender_dir)
    cands = [base] if base.lower().endswith(".exe") else []
    cands.append(os.path.join(base, "blender.exe"))
    # передали каталог версии — exe на уровень выше
    cands.append(os.path.join(os.path.dirname(base), "blender.exe"))
    for p in cands:
        if os.path.isfile(p):
            return p
    return None


def read_file_version(exe_path):
    """FileVersion из ресурса версии PE.

    Возвращает ровно ту строку, что PowerShell отдаёт как
    (Get-Item <exe>).VersionInfo.FileVersion: сначала StringFileInfo\\...\\FileVersion
    (её и показывает .NET), иначе — "a.b.c.d" из VS_FIXEDFILEINFO. При любой
    ошибке или отсутствии ресурса — None: метаданные не должны ломать сборку.
    """
    if not exe_path or os.name != "nt":
        return None
    try:
        from ctypes import wintypes

        ver = ctypes.windll.version
        size = ver.GetFileVersionInfoSizeW(exe_path, None)
        if not size:
            return None
        buf = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(exe_path, 0, size, buf):
            return None
        ptr, n = ctypes.c_void_p(), wintypes.UINT()
        fixed = None
        if ver.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(n)) and n.value >= 52:
            vals = ctypes.cast(ptr, ctypes.POINTER(wintypes.DWORD * 13)).contents
            if vals[0] == 0xFEEF04BD:  # VS_FFI_SIGNATURE
                ms, ls = vals[2], vals[3]
                fixed = "%d.%d.%d.%d" % (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)
        if (ver.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(ptr),
                               ctypes.byref(n)) and n.value >= 4):
            # языков в ресурсе может быть несколько — как и .NET, берём первый
            words = ctypes.cast(ptr, ctypes.POINTER(wintypes.WORD * (n.value // 2))).contents
            count = n.value // 2
            for i in range(0, count - 1, 2):
                sub = "\\StringFileInfo\\%04x%04x\\FileVersion" % (words[i], words[i + 1])
                if ver.VerQueryValueW(buf, sub, ctypes.byref(ptr), ctypes.byref(n)) and n.value:
                    text = ctypes.wstring_at(ptr, n.value).rstrip("\x00").strip()
                    if text:
                        return text
        return fixed
    except Exception:  # noqa: BLE001 — версия нужна только для метаданных
        return None


def looks_like_version(name):
    """Похоже ли имя каталога на версию Blender: "5.3", "4.2.1"."""
    left, dot, right = name.partition(".")
    return bool(dot) and left.isdigit() and right.replace(".", "").isdigit()


def detect_version_dir(src, blender_arg=None):
    """Имя каталога версии ("5.3") по пути к исходникам или установке.

    Раскладка Blender: <установка>/<версия>/scripts/addons_core/cycles/source,
    поэтому версия — компонент пути прямо перед scripts. Запасной вариант —
    каталог установки вида "Blender 5.3". Если определить не удалось — None.
    """
    for path in (src, blender_arg):
        if not path:
            continue
        parts = [p for p in os.path.abspath(path).replace("\\", "/").split("/") if p]
        for i, part in enumerate(parts[:-1]):
            if part.lower() == "scripts" and parts[i + 1] == "addons_core" and i > 0:
                return parts[i - 1]
        for part in parts:
            # "Blender 5.3" — имя установочного каталога, а не версии
            name = part[len("blender "):] if part.lower().startswith("blender ") else part
            if looks_like_version(name):
                return name
    return None


def source_stats(src):
    """Число файлов и суммарный размер дерева исходников (для метаданных)."""
    files = size = 0
    for dirpath, _dirnames, filenames in os.walk(src):
        for name in filenames:
            try:
                size += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                continue
            files += 1
    return files, size


def exe_sha256(exe_path):
    """SHA-256 файла blender.exe (кусками: он ~127 МБ).

    Нужен, чтобы отличать сборки, у которых FileVersion одинаковый: Steam
    обновляет Blender молча и подменяет blender.exe, а строка версии у 5.3.0
    и 5.3.1 совпадает («5.3»). По хешу установщик видит подмену.
    """
    if not exe_path or not os.path.isfile(exe_path):
        return None
    import hashlib

    h = hashlib.sha256()
    try:
        with open(exe_path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def write_meta(out, args, src):
    """Пишет <out>.meta.json — привязку ядра к версии Blender (docs/12 §8).

    blender_version берётся из FileVersion blender.exe, чтобы строка буквально
    совпадала с той, что показывает установщик (cyclesrx.ps1 Get-BlenderVersion).
    Если blender.exe нет (например, задан только --source) — "unknown".
    blender_exe_sha256 — точная привязка к конкретной сборке (см. exe_sha256).
    """
    exe = find_blender_exe(args.blender)
    version = read_file_version(exe)
    if args.blender and not version:
        sys.stderr.write("предупреждение: не удалось прочитать FileVersion %s — "
                         "в метаданных будет unknown\n" % (exe or args.blender))
    files, size = source_stats(src)
    meta = {
        "schema": 1,
        "blender_version": version or "unknown",
        "blender_dir": detect_version_dir(src, args.blender),
        "arch": args.arch,
        "built": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "toolchain": "hipcc+clang17",
        "source_files": files,
        "source_bytes": size,
    }
    # --meta-only не пересобирает ядро: сохраняем исходное время сборки.
    path = out + ".meta.json"
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                old = json.load(f)
            if old.get("built"):
                meta["built"] = old["built"]
        except (OSError, ValueError):
            pass
    digest = exe_sha256(exe)
    if digest:
        meta["blender_exe_sha256"] = digest
    path = out + ".meta.json"
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("Метаданные: %s" % path)
    return path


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
    ap.add_argument("--meta-only", action="store_true",
                    help="не компилировать: только перезаписать <out>.meta.json "
                         "(например, после обновления Blender)")
    args = ap.parse_args(argv)

    src = args.source or (find_source_from_blender(args.blender) if args.blender else None)
    if not src or not os.path.isfile(os.path.join(src, "kernel", "device", "hip", "kernel.cpp")):
        sys.stderr.write("Не найден каталог cycles/source с kernel/device/hip/kernel.cpp\n")
        return 2

    out = args.out or os.path.join(ROOT, "build", "tmp", "kernel_%s.fatbin.zst" % args.arch)
    if args.meta_only:
        if not os.path.isfile(out):
            sys.stderr.write("--meta-only: нет готового ядра %s\n" % out)
            return 2
        print("Метаданные без пересборки: %s" % out)
        return 0 if write_meta(out, args, src) else 3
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
    try:
        write_meta(out, args, src)
    except OSError as ex:
        # без меты ядро остаётся годным, но установщик не проверит версию Blender
        sys.stderr.write("предупреждение: не удалось записать метаданные %s.meta.json: %s\n"
                         % (out, ex))
    if not args.keep_raw:
        try:
            os.remove(raw)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
