#!/usr/bin/env python3
"""Включение HIP-GL interop в готовом blender.exe (без пересборки Blender).

Зачем: в Cycles 5.3 `HIPDevice::should_use_graphics_interop` для OpenGL
скомпилирована как «всегда false» — апстримный гейт из-за бага драйвера 21.40
(#92972) стоит ДО кода определения устройства, поэтому MSVC выбросил мёртвый
код, и в бинаре остаётся функция на 0x4E байт, которая в любом случае
возвращает 0. Из-за этого вьюпорт копирует кадр через хост.

Что делает скрипт: находит эту функцию по сигнатуре (не по жёсткому адресу —
Blender 5.3.x собираются с разными layout'ами) и заменяет её пролог на

    cmp dword ptr [rdx], 1      ; GraphicsInteropDevice::type == OPENGL ?
    jne  .false
    mov  al, 1
    ret
.false:
    xor  eax, eax
    ret

То есть OpenGL получает interop, Vulkan/Metal/None — по-прежнему false
(Vulkan в Cycles для HIP не реализован, соглашаться на него нельзя).

Проверено на драйвере 10.0.3584.0 + gfx803: регистрация PBO, map/unmap и данные
в обе стороны работают (tools/cyclesrx/interop_probe.py, 300/300 циклов).

Использование:
    python tools/cyclesrx/patch_blender_interop.py --blender blender-test
    python tools/cyclesrx/patch_blender_interop.py --blender blender-test --revert
    python tools/cyclesrx/patch_blender_interop.py --blender blender-test --check

Коды возврата: 0 — патч применён/уже стоит/откачен; 2 — сигнатура не найдена
(другая сборка Blender — нужен новый отпечаток); 3 — файл занят или нет прав.
"""

import argparse
import os
import shutil
import struct
import sys

# Пролог непатченной функции (28 байт, 4 байта RIP-смещения — wildcard):
#   push rsi; sub rsp,30h; mov rax,[rip+disp]; xor rsp,rax; mov [rsp+28h],rax;
#   cmp byte [rcx+118h],0; jne +18h
_SIG_TOKENS = ("56 48 83 EC 30 48 8B 05 ?? ?? ?? ?? 48 31 E0 48 89 44 24 28 "
               "80 B9 18 01 00 00 00 75 18").split()
SIGNATURE = bytes(0 if t == "??" else int(t, 16) for t in _SIG_TOKENS)
SIG_MASK = [t != "??" for t in _SIG_TOKENS]


# Патч: cmp dword ptr [rdx],1 / jne .false / mov al,1 / ret / xor eax,eax / ret
PATCH = bytes.fromhex("833A01" "7503" "B001" "C3" "31C0" "C3")
PATCH_LEN = len(PATCH)


def find_blender_exe(path):
    path = os.path.abspath(path)
    for cand in (path, os.path.join(path, "blender.exe")):
        if os.path.isfile(cand) and cand.lower().endswith(".exe"):
            return cand
    raise SystemExit("не нашёл blender.exe: %s" % path)


def mask_matches(data, pos):
    for i, b in enumerate(SIGNATURE):
        if not SIG_MASK[i]:
            continue
        if data[pos + i] != b:
            return False
    return True


def find_signature(data):
    hits = []
    start = 0
    first = SIGNATURE[0]
    while True:
        pos = data.find(first.to_bytes(1, "big"), start)
        if pos < 0:
            break
        if pos + len(SIGNATURE) <= len(data) and mask_matches(data, pos):
            hits.append(pos)
        start = pos + 1
    return hits


def main(argv=None):
    ap = argparse.ArgumentParser(description="HIP-GL interop в готовом blender.exe")
    ap.add_argument("--blender", required=True, help="каталог Blender или сам blender.exe")
    ap.add_argument("--revert", action="store_true", help="вернуть исходный blender.exe")
    ap.add_argument("--check", action="store_true", help="только проверить состояние")
    ap.add_argument("--no-backup", action="store_true", help="не делать резервную копию")
    args = ap.parse_args(argv)

    exe = find_blender_exe(args.blender)
    backup = exe + ".cyclesrx-orig"
    data = bytearray(open(exe, "rb").read())

    hits = find_signature(bytes(data))
    already = bytes(data).find(PATCH) >= 0

    print("Blender: %s (%d байт)" % (exe, len(data)))
    print("сигнатура непатченной функции: %d совпадений" % len(hits))
    print("патч уже стоит: %s" % ("да" if already and not hits else "нет"))

    if args.check:
        return 2 if (not hits and not already) else 0

    if args.revert:
        if not os.path.isfile(backup):
            print("нет резервной копии %s — откатывать нечего" % backup)
            return 2
        shutil.copy2(backup, exe)
        print("восстановлен из %s" % backup)
        return 0

    if already and not hits:
        print("ничего делать не нужно: патч уже применён")
        return 0
    if len(hits) == 0:
        print("сигнатура не найдена — это другая сборка Blender. Нужен новый отпечаток:\n"
              "  возьмите дизассемблер (llvm-pdbutil dump -publics blender.pdb | grep\n"
              "  should_use_graphics_interop@HIPDevice) и обновите SIGNATURE.")
        return 2
    if len(hits) > 1:
        print("сигнатура найдена %d раз — не патчу, чтобы не испортить бинарь" % len(hits))
        return 2

    off = hits[0]
    # Адрес в виртуальном пространстве: ищем секцию, содержащую файловое смещение.
    rva = None
    try:
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        nsec = struct.unpack_from("<H", data, pe + 6)[0]
        opt = pe + 24
        so = opt + struct.unpack_from("<H", data, pe + 20)[0]
        for i in range(nsec):
            o = so + i * 40
            vsz, va, rsz, ra = struct.unpack_from("<IIII", data, o + 8)
            if ra <= off < ra + rsz:
                rva = va + (off - ra)
                break
    except Exception:
        pass

    print("функция найдена по файловому смещению 0x%X%s" %
          (off, (" (RVA 0x%X)" % rva) if rva else ""))
    print("было: %s" % " ".join("%02X" % b for b in data[off:off + PATCH_LEN]))
    data[off:off + PATCH_LEN] = PATCH
    print("стало: %s" % " ".join("%02X" % b for b in data[off:off + PATCH_LEN]))

    if not args.no_backup and not os.path.isfile(backup):
        shutil.copy2(exe, backup)
        print("резервная копия: %s" % backup)

    try:
        with open(exe, "r+b") as f:
            f.seek(off)
            f.write(PATCH)
    except OSError as ex:
        print("не удалось записать %s: %s (Blender запущен?)" % (exe, ex))
        return 3

    print("готово. Проверка: перезапустите Blender и смотрите вьюпорт;\n"
          "откат: --revert (копия %s)." % os.path.basename(backup))
    print("важно: после патча blender.exe его sha256 меняется — обновите мету ядра:\n"
          "  python tools/cyclesrx/build_kernel.py --blender \"%s\" --meta-only"
          % os.path.dirname(exe))
    return 0


if __name__ == "__main__":
    sys.exit(main())
