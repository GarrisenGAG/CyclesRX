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
PATCH_DIR = os.path.join(ROOT, "patches", "cycles-gfx803")


def kernel_patches(patch_dir=PATCH_DIR):
    """Патчи, которые меняют именно ядро (`src/kernel/...`).

    Blender поставляет исходники Cycles как есть, без наших gfx803-фиксов:
    без 0006/0007 тени на плоских гранях считаются неверно, без 0005 не
    компилируются объёмы. Патчи 0001–0004, 0008, 0009 — host-сторона
    (`src/device`, `src/app`, CMake), к ядру отношения не имеют.
    """
    result = []
    if not os.path.isdir(patch_dir):
        return result
    for name in sorted(os.listdir(patch_dir)):
        if not name.endswith(".patch"):
            continue
        path = os.path.join(patch_dir, name)
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        files = []
        for line in text.splitlines():
            if line.startswith("diff --git "):
                parts = line.split(" b/")
                if len(parts) == 2:
                    files.append(parts[1].strip())
        if files and all(f.startswith("src/kernel/") for f in files):
            result.append((name, path))
    return result


CR = chr(13)
LF = chr(10)
CRLF = CR + LF


def _read_text_keep_eol(path):
    with open(path, "rb") as f:
        data = f.read()
    crlf = (CR.encode() + LF.encode()) in data
    text = data.decode("utf-8", "surrogateescape")
    return text.replace(CRLF, LF), crlf


def _write_text_keep_eol(path, text, crlf):
    if crlf:
        text = text.replace(LF, CRLF)
    with open(path, "wb") as f:
        f.write(text.encode("utf-8", "surrogateescape"))


def apply_unified_patch(dest_root, patch_path, strip=2):
    """Наложить unified-diff на файлы в dest_root вручную.

    Почему не `git apply`: внутри рабочего дерева git трактует пути патча
    относительно корня репозитория и молча пропускает несовпавшие — команда
    возвращает 0, а файлы не меняются. Плюс наши патчи в LF, а исходники
    Blender в CRLF, и контекст не совпадает побайтово. Здесь контекст
    сравнивается без учёта хвостовых пробелов и CR, а EOL файла сохраняется.
    """
    import re as _re

    with open(patch_path, encoding="utf-8", errors="surrogateescape") as f:
        lines = f.read().splitlines()

    i = 0
    touched = []
    while i < len(lines):
        if not lines[i].startswith("diff --git "):
            i += 1
            continue
        i += 1
        while i < len(lines) and not lines[i].startswith("--- "):
            i += 1
        if i >= len(lines):
            break
        old_path = lines[i][4:].split("\t")[0].strip()
        i += 1
        new_path = lines[i][4:].split("\t")[0].strip()
        i += 1
        rel = "/".join(new_path.split("/")[strip:])
        target = os.path.join(dest_root, rel)
        if not os.path.isfile(target):
            raise SystemExit("патч %s: нет файла %s" % (os.path.basename(patch_path), target))

        text, crlf = _read_text_keep_eol(target)
        src = text.split("\n")
        delta = 0
        while i < len(lines) and lines[i].startswith("@@"):
            m = _re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", lines[i])
            if not m:
                raise SystemExit("патч %s: не разобран заголовок %r" %
                                 (os.path.basename(patch_path), lines[i]))
            old_start = int(m.group(1))
            old_count = int(m.group(2) or 1)
            i += 1
            body = []
            while i < len(lines) and lines[i][:1] in (" ", "+", "-", "\\"):
                body.append(lines[i])
                i += 1

            pos = old_start - 1 + delta
            consumed = 0
            for hl in body:
                tag, content = hl[:1], hl[1:]
                if tag == "\\":
                    continue
                if tag == " ":
                    if pos >= len(src) or src[pos].rstrip() != content.rstrip():
                        raise SystemExit(
                            "патч %s не лёг: %s:%d\n  ожидалось: %r\n  в файле:   %r"
                            % (os.path.basename(patch_path), rel, pos + 1,
                               content.rstrip(), src[pos].rstrip() if pos < len(src) else None))
                    pos += 1
                    consumed += 1
                elif tag == "-":
                    if pos >= len(src) or src[pos].rstrip() != content.rstrip():
                        raise SystemExit(
                            "патч %s не лёг: %s:%d (удаление)\n  ожидалось: %r\n  в файле:   %r"
                            % (os.path.basename(patch_path), rel, pos + 1,
                               content.rstrip(), src[pos].rstrip() if pos < len(src) else None))
                    del src[pos]
                    consumed += 1
                    delta -= 1
                elif tag == "+":
                    src.insert(pos, content)
                    pos += 1
                    delta += 1
            if consumed != old_count:
                raise SystemExit("патч %s: гун ожидал %d строк, разобрано %d"
                                 % (os.path.basename(patch_path), old_count, consumed))

        _write_text_keep_eol(target, "\n".join(src), crlf)
        touched.append(rel)
    return touched


def prepare_patched_source(src, work_dir):
    """Копия исходников с наложенными kernel-патчами (a/src/... -> kernel/...).

    Исходники Blender трогать нельзя (это установка пользователя), поэтому
    собираем из копии. Если патч не лёг — это ошибка, а не повод собрать ядро
    без фиксов: иначе молча получится kernel с неправильными тенями.
    """
    import shutil

    dest = os.path.join(work_dir, "src-patched")
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    os.makedirs(work_dir, exist_ok=True)
    shutil.copytree(src, dest)
    applied = []
    for name, path in kernel_patches():
        touched = apply_unified_patch(dest, path, strip=2)
        applied.append("%s (%s)" % (name, ", ".join(touched)))
    return dest, applied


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
    # --meta-only не пересобирает ядро: сохраняем исходное время сборки и
    # список наложенных патчей (их в этом режиме не пересчитывают).
    path = out + ".meta.json"
    old = {}
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                old = json.load(f)
            if old.get("built"):
                meta["built"] = old["built"]
        except (OSError, ValueError):
            old = {}
    patches = getattr(args, "source_patches", None) or old.get("source_patches") or []
    if patches:
        meta["source_patches"] = patches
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
    ap.add_argument("--patches", choices=("auto", "none"), default="auto",
                    help="auto — наложить kernel-патчи из patches/cycles-gfx803 на копию "
                         "исходников (по умолчанию), none — собирать как есть")
    ap.add_argument("--patch-dir", default=PATCH_DIR, help="каталог с патчами")
    args = ap.parse_args(argv)

    src = args.source or (find_source_from_blender(args.blender) if args.blender else None)
    if not src or not os.path.isfile(os.path.join(src, "kernel", "device", "hip", "kernel.cpp")):
        sys.stderr.write("Не найден каталог cycles/source с kernel/device/hip/kernel.cpp\n")
        return 2

    # Метаданные описывают исходники Blender как есть (по ним установщик сверяет
    # версию), а компилируем — копию с нашими kernel-патчами.
    stats_src = src
    args.source_patches = []
    if args.patches == "auto" and not args.meta_only:
        src, args.source_patches = prepare_patched_source(
            src, os.path.join(ROOT, "build", "tmp", "kernel-src"))
        if args.source_patches:
            print("Патчи ядра: %s" % ", ".join(args.source_patches))
        else:
            print("Патчи ядра: нет (в %s нечего накладывать)" % args.patch_dir)

    out = args.out or os.path.join(ROOT, "build", "tmp", "kernel_%s.fatbin.zst" % args.arch)
    if args.meta_only:
        if not os.path.isfile(out):
            sys.stderr.write("--meta-only: нет готового ядра %s\n" % out)
            return 2
        print("Метаданные без пересборки: %s" % out)
        return 0 if write_meta(out, args, stats_src) else 3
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
        write_meta(out, args, stats_src)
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
