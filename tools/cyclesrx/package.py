#!/usr/bin/env python3
"""Сборка распространяемого комплекта CyclesRX (папка dist/CyclesRX).

Кладёт рядом: установщик, самотест, откат, рендер с повторами и сами артефакты
(шим + предкомпилированное ядро gfx803). Пользователь запускает
`dist\\CyclesRX\\Install-CyclesRX.cmd`.

  python package.py                      # взять собранные артефакты из проекта
  python package.py --kernel path.zst --shim path.dll --out dist

Если рядом с ядром лежит <kernel>.meta.json (его пишет build_kernel.py), он
поставляется как files/kernel_gfx803.meta.json — по нему установщик проверяет,
что ядро собрано для установленной версии Blender (docs/12 §8).
"""

import argparse
import codecs
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))

FILES = [
    "Install-CyclesRX.cmd",
    "cyclesrx.ps1",
    "selftest.py",
    "force_gpu.py",
    "verify_features.py",
    "Render-Retry.cmd",
    "render_retry.ps1",
]

README = """CyclesRX — Cycles на старых Radeon (gfx803 / Polaris) в Blender
============================================================

Что это
-------
Комплект добавляет в установленный Blender поддержку рендера Cycles на GPU
для видеокарт AMD GCN 4-го поколения (RX 470/480/570/580/590, R9 Fury/Nano):
их архитектуру gfx803 AMD выпилила из ROCm и LLVM, но драйверный HIP 5.7
исполнять такой код ещё умеет — им и пользуемся.

Что нового в 1.0
----------------
  * Тени на плоских гранях (плоскость, куб): раньше они теряли весь прямой свет.
    Теперь теневые лучи идут инлайновым путём, а для плоских треугольников начало
    луча смещается по нормали — GPU-кадр совпадает с CPU.
  * Ядро больше не нужно собирать руками: CI-джоба (`tools/cyclesrx/ci`,
    `.github/workflows/kernel-gfx803.yml`) собирает `kernel_gfx803` из исходников
    установленного Blender, накладывает kernel-патчи, прогоняет проверки на GPU
    и пакует комплект. Сборка воспроизводима побайтово.
  * Приёмка расширена: `--only-cryptomatte` (мат объекта, GPU = CPU) и
    `--only-procedural`, `--only-shadow`, `--only-bake`, `--only-light-linking`.
  * Standalone Cycles пишет PNG/JPEG с настоящим view transform (OCIO, при
    отсутствии конфига — gamma 1/2.2); раньше PNG уходил сырым линейным.
  * shim 1.2: журнал interop-вызовов (`interop: ... -> rc=N`) и диагностика
    утечки `release()` (`CYCLESRX_HIP_HOOK_DIAG=1`, `CYCLESRX_HIP_LEAK_FIX=1`).
  * Вьюпортный interop: гейт в `blender.exe` снимается
    `tools/cyclesrx/patch_blender_interop.py`; по умолчанию вьюпорт, как и
    раньше, обновляется копированием кадра (см. `docs/12 §13.1`).

Из чего состоит
---------------
  amdhip64_6.dll              шим: переходник с HIP 6 (его ждёт Cycles в
                              Blender 5.x) на драйверный HIP 5.7; правит
                              compute capability для gfx80x, версию драйвера,
                              раскладку hipDeviceProp_t и включает режим
                              совместимости (синхронные копии + поллинг);
  kernel_gfx803.fatbin.zst    ядро Cycles, заранее собранное под gfx803 —
                              JIT-компиляция в Windows-сборке Blender недоступна,
                              без этого файла GPU-рендер не запустится.

Установка
---------
  1. Запустить Install-CyclesRX.cmd (двойной клик).
  2. Если Blender не найден автоматически — указать каталог:
       Install-CyclesRX.cmd -Blender "C:\\Program Files\\Blender Foundation\\Blender 5.3"
  3. Установщик кладёт два файла, делает пробный рендер на GPU и пишет,
     сколько попыток понадобилось.

Обновление Blender
------------------
Ядро собрано из исходников конкретной версии Blender и привязано к ней: у
разных версий расходится раскладка KernelGlobals, и чужое ядро молча даст
мусор. Установщик сверяет версию и sha256 blender.exe:
  * patch-уровень (5.3.0 -> 5.3.1) — предупреждение и обязательный пробный
    рендер, установка продолжается;
  * minor/major (5.3 -> 5.4) — отказ (код 2), пока не выйдет комплект под
    новую версию.
Пересобрать ядро самому можно, но нужен тулчейн: clang 17 из HIP SDK 5.7 и
STL от VS 17.8 (установка — docs/06-build-windows.md), затем
  python tools/cyclesrx/build_kernel.py --blender "<каталог Blender>" \\
         --out build/tmp/kernel_gfx803.fatbin.zst
(~8 минут). Без тулчейна честный путь один: обновился Blender — ждите новый
комплект ядра; ставить старое ядро через -Force не стоит.

Что НЕ меняется
--------------
  blender.exe и остальные файлы Blender не правятся. Добавляются только:
    <Blender>\\amdhip64_6.dll
    <Blender>\\<версия>\\scripts\\addons_core\\cycles\\lib\\kernel_gfx803.fatbin.zst
  Список и резервные копии — <Blender>\\.cyclesrx\\manifest.json.
  Полный откат: Install-CyclesRX.cmd -Revert (или -Revert -Blender <путь>).

Использование
-------------
  * В Blender: Preferences → System → Cycles Render Devices → HIP;
    устройство "AMD Radeon RX 580 ..." должно появиться в списке.
    Дальше Render Properties → Device = GPU Compute.
  * Вьюпорт: Viewport Shading = Rendered — работает через обычный механизм
    Cycles (если interop недоступен, картинка приходит копированием с GPU).
  * Компоузер, денойз (OIDN на CPU), пассы, текстуры, объёмы, волосы, motion
    blur, subdivision, shadow catcher, light tree — всё штатное, отдельных
    настроек не требуется.

Ограничение драйвера и обход
---------------------------
Без шима драйверный HIP 5.7 на gfx803 падает внутри amdhip64.dll примерно в
половине запусков (баг драйвера, а не Cycles). Шим обходит это: подменяет в памяти
драйвера функцию release() и пропускает вызов для заведомо испорченного
указателя. Функция ищется по отпечатку, поэтому на проверенной сборке
драйвера (amdhip64.dll 10.0.3584.0) обход включается сам.
  * другая версия драйвера — установщик предупредит, рендер может падать;
    тогда используйте Render-Retry.cmd (повтор процесса, пока не появится файл);
  * статус обхода: %TEMP%\\cyclesrx-hook.status (installed/match/skipped);
  * побочный эффект обхода: пропущенный release() не освобождает объект
    драйвера — на длинном рендере это ~44 МБ/ч (замерено на 8-часовом соаке:
    +378 МБ; контроль на CPU — 0). Для 1–2-часового рендера это +50–100 МБ;
  * проверка текущего состояния: Install-CyclesRX.cmd -DryRun.

Диагностика
-----------
  %TEMP%\\cyclesrx-hip.log      журнал шима (CYCLESRX_HIP_LOG=2 — подробный)
  %TEMP%\\cyclesrx_verify.log   журнал пробного рендера
  переменные: CYCLESRX_HIP_COMPAT=0|1, CYCLESRX_HIP_SERIALIZE=0|1,
              CYCLESRX_HIP_LOG=0|1|2, CYCLESRX_HIP_CC_SPOOF=0|1

Известные сообщения в консоли
-----------------------------
  cycles | WARNING CUEW initialization failed: Error opening the library
      Это загрузчик CUDA: на машине без NVIDIA ему нечего открыть. К HIP
      отношения не имеет — рендер идёт через amdhip64_6.dll, устройства
      перечисляются как CPU + HIP. Появляется при перечислении устройств
      (в том числе в headless-режиме) и без пересборки Blender не глушится.
"""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--shim", default=os.path.join(HERE, "hip_shim", "amdhip64_6.dll"))
    ap.add_argument("--kernel", default=os.path.join(ROOT, "build", "tmp", "kernel_gfx803.fatbin.zst"))
    ap.add_argument("--out", default=os.path.join(ROOT, "dist"))
    args = ap.parse_args(argv)

    dist = os.path.join(args.out, "CyclesRX")
    files_dir = os.path.join(dist, "files")
    if os.path.isdir(dist):
        shutil.rmtree(dist)
    os.makedirs(files_dir)

    missing = []
    for name in FILES:
        src = os.path.join(HERE, name)
        if not os.path.isfile(src):
            missing.append(name)
            continue
        dst = os.path.join(dist, name)
        shutil.copy2(src, dst)
        if name.lower().endswith(".ps1"):
            # PowerShell 5.1 читает .ps1 без BOM как ANSI и ломается на кириллице
            data = open(dst, "rb").read()
            if not data.startswith(codecs.BOM_UTF8):
                with open(dst, "wb") as f:
                    f.write(codecs.BOM_UTF8 + data)

    for src, dst in ((args.shim, "amdhip64_6.dll"), (args.kernel, "kernel_gfx803.fatbin.zst")):
        if not os.path.isfile(src):
            missing.append(src)
            continue
        shutil.copy2(src, os.path.join(files_dir, dst))

    # Метаданные ядра (docs/12 §8). Их отсутствие — предупреждение, а не ошибка:
    # комплект без меты ставится, но установщик не сможет сверить версию Blender.
    if os.path.isfile(args.kernel):
        meta_src = args.kernel + ".meta.json"
        if os.path.isfile(meta_src):
            shutil.copy2(meta_src, os.path.join(files_dir, "kernel_gfx803.meta.json"))
        else:
            sys.stderr.write("предупреждение: нет метаданных ядра %s — комплект соберётся "
                             "без проверки версии Blender\n" % meta_src)

    with open(os.path.join(dist, "README.txt"), "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(README)

    if missing:
        sys.stderr.write("не хватает файлов:\n  " + "\n  ".join(missing) + "\n")
        return 1

    total = 0
    for dp, dn, fn in os.walk(dist):
        for f in fn:
            total += os.path.getsize(os.path.join(dp, f))
    print("комплект собран: %s (%.1f МБ)" % (dist, total / 1e6))
    for dp, dn, fn in os.walk(dist):
        for f in sorted(fn):
            p = os.path.join(dp, f)
            print("  %-40s %8.1f КБ" % (os.path.relpath(p, dist), os.path.getsize(p) / 1024.0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
