CyclesRX — Cycles на старых Radeon (gfx803 / Polaris) в Blender
============================================================

Что это
-------
Комплект добавляет в установленный Blender поддержку рендера Cycles на GPU
для видеокарт AMD GCN 4-го поколения (RX 470/480/570/580/590, R9 Fury/Nano):
их архитектуру gfx803 AMD выпилила из ROCm и LLVM, но драйверный HIP 5.7
исполнять такой код ещё умеет — им и пользуемся.

Из чего состоит
--------------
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
       Install-CyclesRX.cmd -Blender "C:\Program Files\Blender Foundation\Blender 5.3"
  3. Установщик кладёт два файла, делает пробный рендер на GPU и пишет,
     сколько попыток понадобилось.

Что НЕ меняется
--------------
  blender.exe и остальные файлы Blender не правятся. Добавляются только:
    <Blender>\amdhip64_6.dll
    <Blender>\<версия>\scripts\addons_core\cycles\lib\kernel_gfx803.fatbin.zst
  Список и резервные копии — <Blender>\.cyclesrx\manifest.json.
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

Ограничение драйвера (важно)
---------------------------
Драйверный HIP 5.7 на gfx803 примерно в половине запусков падает внутри
amdhip64.dll (гонка в completion-пути). Это баг драйвера, а не Cycles.
  * фоновый рендер: используйте Render-Retry.cmd — он повторяет процесс,
    пока не появится файл (падения всегда ранние, работа почти не теряется);
  * интерактивно: при падении просто запустите Blender заново;
  * проверка текущего состояния: Install-CyclesRX.cmd -DryRun.

Диагностика
-----------
  %TEMP%\cyclesrx-hip.log      журнал шима (CYCLESRX_HIP_LOG=2 — подробный)
  %TEMP%\cyclesrx_verify.log   журнал пробного рендера
  переменные: CYCLESRX_HIP_COMPAT=0|1, CYCLESRX_HIP_SERIALIZE=0|1,
              CYCLESRX_HIP_LOG=0|1|2, CYCLESRX_HIP_CC_SPOOF=0|1
