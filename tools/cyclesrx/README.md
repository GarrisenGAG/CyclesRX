# tools/cyclesrx — интеграция Cycles на gfx803 в готовый Blender

Комплект, который делает так, чтобы Cycles в **установленном** Blender рендерил на
старых Radeon (Polaris: RX 470/480/570/580/590, gfx803). `blender.exe` не
модифицируется: добавляются шим `amdhip64_6.dll` и предкомпилированное ядро
`kernel_gfx803.fatbin.zst`.

Подробности и результаты проверок — `docs/09-blender-integration.md`.

## Что где

| Файл | Назначение |
|---|---|
| `Install-CyclesRX.cmd` / `cyclesrx.ps1` | установщик: находит Blender, ставит 2 файла, делает пробный рендер, умеет `-Revert` |
| `selftest.py` | самотест: HIP-устройство, рендер, денойз, компоузер, PNG |
| `verify_features.py` | сцена-комбайн на 12 функций + сравнение с CPU-эталоном |
| `viewport_check.py` | GUI-проверка вьюпорта (Rendered + скриншот + выход) |
| `Render-Retry.cmd` / `render_retry.ps1` | фоновый рендер .blend с повторами (принудительно Cycles + GPU, обход гонки драйвера) |
| `force_gpu.py` | переводит сцену на Cycles + HIP-устройство (используется `Render-Retry.cmd`) |
| `test_stability.sh` | статистика падений драйвера: N запусков подряд (`--json` — машинная сводка) |
| `soak_gui.py` | длинная GUI-сессия: периодические рендеры + память процесса, 8 ч (нужен рабочий WGL) |
| `soak_headless.py` | то же без GUI: один процесс Blender, рендер каждые N минут, CSV + дрейф памяти + `skipped` |
| `soak_leak.ps1` | длинный рендер + замер роста памяти и счётчика пропущенных `release()` |
| `diag/collect_gpu_hang.ps1` | диагностика подвисаний/TDR: журналы, драйвер, TDR-реестр, дампы, логи, `.blend` в zip |
| `verify_features_gpu.sh` | прогон сцены-комбайна на GPU с повторами |
| `build_kernel.py` | сборка ядра gfx803 из `...\cycles\source` установленного Blender. Сам накладывает kernel-патчи (`--patches auto`: 0005, 0006, 0007 на копию исходников) и пишет `<out>.meta.json`: версия, sha256 `blender.exe`, `source_patches`. `--meta-only` обновляет мету без пересборки |
| `patch_blender_interop.py` | снимает апстримный гейт в готовом `blender.exe`: `HIPDevice::should_use_graphics_interop` для OPENGL → true (сигнатура + `--revert`/`--check`); Vulkan/Metal остаются false |
| `../setup/` | графический установщик `CyclesRX-Setup.exe`: один exe с ядром и шимом внутри, автоопределение Blender, установка с бэкапами, опциональный патч interop, удаление. Тихий режим `/selftest`, `/install`, `/uninstall` |
| `interop_probe.py` | проверка HIP-GL interop: скрытое окно + WGL, регистрация PBO/текстуры, map/unmap, паритет данных, замер цены копии против interop (12.12: работает, 300/300 циклов) |
| `ci/kernel_job.py` | CI-джоба ядра: мета → сборка → установка в Blender → `verify_features` → `package.py` → `manifest.json` (`--force`, `--skip-build`, `--check`) |
| `package.py` | сборка `dist\CyclesRX` (установщик + артефакты) |
| `hip_shim/` | исходники шима: `gen_shim.py`, `shim.c`, `props5_tu.c`, `props6_tu.c`, `build_shim.bat` |

## Быстрый цикл разработки

```bash
# 1. Перегенерировать таблицы из заголовков hipew и собрать шим
python tools/cyclesrx/hip_shim/gen_shim.py
cmd //c tools/cyclesrx/hip_shim/build_shim.bat      # нужен MSVC (vcvars64.bat)

# 2. Пересобрать ядро под gfx803 из исходников установленного Blender (~5 мин)
python tools/cyclesrx/build_kernel.py --blender "C:/Program Files (x86)/Steam/steamapps/common/Blender" \
       --out build/tmp/kernel_gfx803.fatbin.zst

# 3. Проверить на установленном Blender
bash tools/cyclesrx/test_stability.sh 8
bash tools/cyclesrx/verify_features_gpu.sh 6

# 4. Собрать дистрибутив
python tools/cyclesrx/package.py --kernel build/tmp/kernel_gfx803.fatbin.zst
```

Проверка ядра «в изоляции» (без Blender): `tools/exp-gfx803/host_hip_module.exe`
или ctypes-проба, которая грузит `amdhip64_6.dll` и вызывает
`hipGetDevicePropertiesR0600` / `hipModuleLoadData`.

## Переменные окружения шима

| Переменная | По умолчанию | Что делает |
|---|---|---|
| `CYCLESRX_HIP_COMPAT` | 1 | синхронные копии, `hipStreamDefault`, поллинг вместо `hipStreamSynchronize` |
| `CYCLESRX_HIP_LOG` | 1 | журнал в `%TEMP%\cyclesrx-hip.log`; 0 — тихо, 2 — каждый запуск ядра |
| `CYCLESRX_HIP_SERIALIZE` | 0 | мьютекс вокруг запусков ядер |
| `CYCLESRX_HIP_SINGLE_STREAM` | 0 | все очереди на одном stream |
| `CYCLESRX_HIP_NO_HOSTMAP` | 0 | не сообщать `canMapHostMemory` |
| `CYCLESRX_HIP_CC_SPOOF` | 1 | отдавать compute capability 10.0 для gfx80x |
| `CYCLESRX_HIP_WARMUP` | 0 | прогрев рантайма (malloc/memset/sync) в `hipInit` |
| `CYCLESRX_HIP_NO_LMEM_RESIZE` | 0 | убрать флаг `hipDeviceLmemResizeToMax` из контекста |
| `CYCLESRX_HIP_LAUNCH_API` | normal | `ext` → `hipExtModuleLaunchKernel`, `hcc` → `hipHccModuleLaunchKernel` (обход багованной ветки, см. docs/10) |
| `CYCLESRX_HIP_SYNC_LAUNCH` | 0 | синхронизация после каждого запуска ядра (диагностика lifetime аргументов) |
| `CYCLESRX_HIP_WARM_KERNELS` | 0 | трогать метаданные каждой функции (`hipFuncGetAttribute` + occupancy) сразу после `hipModuleGetFunction` |
| `CYCLESRX_HIP_WARM_PREFIX` | 0 | «прогреть» `kernel_gpu_prefix_sum` сразу при получении функции (запуск `n=0`, безопасно: тело ядра под `if (num_values >= local_size)`) — проверка гипотезы H6 |
| `CYCLESRX_HIP_HOOK_RELEASE` | 1 | подменять в памяти драйвера `release()`, чтобы пропускать `release()` для заведомо мусорного указателя — это и есть обход падений (см. docs/11 §13.8); `0` — выключить. Функция ищется **по отпечатку** (48 байт в `.text`), а не по жёсткому смещению: на проверенной сборке находится `+0x3A8D60`, на другой — хук не ставится, и в `%TEMP%\cyclesrx-hook.status` пишется `installed=0 match=missing|ambiguous` |
| `CYCLESRX_HIP_VEH` | 0 | vectored exception handler: при AV внутри драйвера пишет регистры и стек, развёрнутый по `.pdata`, в `%TEMP%\cyclesrx-veh.log` |
| `CYCLESRX_HIP_EMU_PREFIX` | — | **удалено из поставки**: эмуляция `kernel_gpu_prefix_sum` на CPU не убирает падения (24 запуска: 9 успехов / 15 падений) и компилируется только с `-DCYCLESRX_ENABLE_EMU` для диагностики |
| `CYCLESRX_HIP_RUNTIME` | — | путь к другому `amdhip64.dll` (тестирование иного рантайма без правки системы) |
| `CYCLESRX_HIP_LEAK_FIX` | 0 | путь B против утечки: искать освобождаемый объект по vtable соседа (проверено — неоднозначно, оставлено для диагностики) |
| `CYCLESRX_HIP_HOOK_DIAG` | 0 | диагностика пропущенного `release()`: стек с модульными смещениями, регистры вызывающего, массив детей объекта (первые 40 пропусков). Именно ей локализована утечка — `docs/12 §0.2` |
| `CYCLESRX_HIP_GL_INTEROP` | — | в **пересобранном Blender** с патчем `0008`: разрешает GL-interop для вьюпорта вместо копирования кадра (проверено `interop_probe.py`: 4,4 мс → 0,03 мс на кадр 1080p). По умолчанию апстримное поведение — копирование |
| `CYCLESRX_OCIO_CONFIG` | — | (standalone) путь к `config.ocio`, например `<Blender>/<ver>/datafiles/colormanagement/config.ocio`: включает display-view transform для PNG/JPEG (патч `0009`) |
| `CYCLESRX_OCIO` | 1 | `0` — принудительно gamma 1/2.2 вместо OCIO (сравнение путей) |
| `CYCLESRX_OCIO_VIEW` / `CYCLESRX_OCIO_DISPLAY` | — | переопределить view/display (по умолчанию — из конфига) |

Статус хука: `%TEMP%\cyclesrx-hook.status` — одна строка `installed=… offset=… match=… skipped=…`;
её читает установщик (предупреждение) и соак утечки (`soak_leak.ps1`).

> ⚠️ Не кладите чужие `amdhip64_*.dll` в `PATH`: Blender 5.3 перебирает имена
> `amdhip64_6.dll` → `amdhip64_7.dll` и, найдя, например, рантайм HIP 7.2,
> загрузит его вместо шима и упадёт в его `DllMain`.

Настройки процесса — только через окружение: шим не читает файлов.

## Грабли (проверено на практике)

- **Standalone собирается как HIP6-клиент** (`-DCYCLESRX_HIP_SDK_5=OFF`, это делает
  `work/build-hip.bat`) и грузит `amdhip64_6.dll` — тот же шим, что и Blender.
  Шим сам находит системный `amdhip64.dll` по абсолютному пути, поэтому класть
  его под именем `amdhip64.dll` не нужно (иначе была бы рекурсия).

- **Ядро должно быть собрано из `source/` того Blender, в который ставится.** Другая
  минорная версия = другой ABI `KernelGlobals`; ядро либо не загрузится, либо даст
  мусор.
- **Не собирать ядро без `-amdgpu-early-inline-all`** — драйвер загрузит модуль, но
  выдаст чёрный кадр (это делает обёртка `tools/toolchain/hipcc`).
- **`hipMemoryType` и `HIP_MEMCPY3D` в HIP 5 и HIP 6 разные** — без перекладки в
  шиме падают image-текстуры (`Invalid value in hipDrvMemcpy2DUnaligned`).
- **`.ps1` для PowerShell 5.1 сохранять с BOM (UTF-8)**, иначе кириллица ломает
  парсер; `.cmd` держать ASCII-only.
- **Линковщик из тулчейна не принимает forwarders в `.def`** — форвардеры
  генерируются на C (`gen/shim_forward.c`).
- **Без шима драйвер gfx803 падает ~50 % запусков.** Это не регрессия: шим обходит
  это хуком `release()` (поиск по отпечатку, статус в `%TEMP%\cyclesrx-hook.status`).
  С хуком серия 300/300 без падений. На чужой сборке драйвера хук не встаёт —
  тогда `Render-Retry.cmd`.
