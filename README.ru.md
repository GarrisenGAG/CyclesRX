# CyclesRX — современный Cycles на старых Radeon RX (gfx803 / Polaris)

Проект: вернуть GPU-рендер Cycles (Blender 5.3) на видеокарты AMD Polaris —
RX 470 / 480 / 570 / 580 / 590 (архитектура **gfx803**), которые AMD выпилила из
ROCm ещё в версии 4.5, а из LLVM — в 18-й.

**Статус: работает.** Тулчейн gfx803 собран, Cycles 5.3 рендерит через HIP-бекенд,
результат совпадает с CPU (≤1/255 в единичных пикселях). Полный отчёт — `IMPLEMENTED.md`.

Ограничение драйвера HIP 5.7 (падение `amdhip64+0x3A8D72` примерно в половине
запусков процесса) **обойдено**: шим подменяет в памяти драйвера его же
`release()` и пропускает освобождение заведомо мусорного указателя. Проверено:
серия 12/12 без падений, паритет с CPU не изменился (те же `max=0.0196`,
0.02 % пикселей). Подробности и границы применимости — `docs/11-full-dossier.md`
§12.8. Прежний страховочный вариант `work/render-retry.bat` (повторы в отдельных
процессах) остаётся рабочим и ничего не ломает.

**Cycles в обычном Blender 5.3 — тоже работает.** Есть два пути:
`CyclesRX-Setup-1.0.0.exe` из [релизов](https://github.com/GarrisenGAG/CyclesRX/releases)
(один файл, внутри уже лежат шим и ядро; сам находит Blender, ставит, удаляет,
по галочке снимает гейт вьюпортного interop с копией `blender.exe.cyclesrx-orig`)
и переносной `dist\CyclesRX\Install-CyclesRX.cmd` из архива, который печатает план,
делает пробный рендер и умеет `-Revert`. `blender.exe` не меняется, если не
трогать галочку `Patch interop`. Подробности —
[docs/09-blender-integration.md](docs/09-blender-integration.md).

## Быстрый старт: Blender

Проще всего: скачать `CyclesRX-Setup-1.0.0.exe` из релизов, запустить и нажать
`Install` (путь подставится сам, второй клик нужен только для удаления или для
установки поверх другой версии Blender).

Переносной путь из архива:

```bat
rem собрать комплект (один раз; нужны MSVC и toolchain из этого репозитория)
python tools\cyclesrx\package.py --kernel build\tmp\kernel_gfx803.fatbin.zst

rem установить в найденный Blender и проверить рендером
dist\CyclesRX\Install-CyclesRX.cmd

rem откат
dist\CyclesRX\Install-CyclesRX.cmd -Revert
```

После установки: `Preferences → System → Cycles Render Devices → HIP`, устройство
`AMD Radeon RX 580 …` появляется в списке; в Render Properties — `Device = GPU Compute`.
Фоновые рендеры лучше запускать через `Render-Retry.cmd` (обход падений драйвера).

## Отчёт о реализации

Что именно сделано, с цифрами и списком известных проблем — **[IMPLEMENTED.md](IMPLEMENTED.md)**.

## Рабочая среда (что уже готово)

| Что | Где |
|---|---|
| Тулчейн gfx803 (HIP SDK 5.7.1 + STL от VS 17.8 + обёртка hipcc) | `tools/toolchain/`, `docs/06-build-windows.md` §7 |
| Git-дерево Cycles для патчей | `work/cycles` (тег `v5.3.0`, зависимости в `lib/windows_x64`) |
| Переменные окружения | `work/env.bat` |
| Сборка CPU / HIP | `work/build-cpu.bat`, `work/build-hip.bat` |
| Смоук-тест рендера | `work/test-hip.bat` |
| **Рендер с повторами (обходит падения драйвера)** | `work/render-retry.bat` |
| Патчи Cycles под gfx803 (4 шт.) | `patches/cycles-gfx803/` |
| Пробники и эксперименты | `tools/probe/`, `tools/exp-gfx803/` |

## Главный вывод разведки

Драйвер AMD на этой машине **уже умеет** всё, что нужно:

| Проверка | Результат |
|---|---|
| OpenCL 2.0 (AMD-APP 3584.0) видит RX 580 как `Ellesmere` | да, 32 CU, 8 ГБ, subgroups, fp16 |
| Компиляция и запуск OpenCL-ядра | 51 мс, **1048.7 GFLOP/s** fp32 |
| HIP 5.7 из драйвера видит карту | да, 1 устройство, 8 ГБ |
| **Загрузка и исполнение gfx803 код-объекта через HIP** | **да** (`hipModuleLoadData` → `42.0`) |

То есть проблема не в железе и не в драйвере, а в тулчейне и в двух строчках гейта
в самом Cycles. Подробности — `docs/04-strategy.md`.

## Производительность (GPU vs CPU)

CPU-эталон — Xeon E5-2650 v2 (8C/8T), полное время процесса:

| Сцена | GPU | CPU | Ускорение |
|---|---|---|---|
| monkey flat, 1280×720, 256 spp | 10.7 с | 48.8 с | **4.6×** |
| monkey flat, 800×500, 256 spp | 8.0 с | 26.5 с | **3.3×** |
| cube+sky hosek, 800×500, 256 spp | 5.9 с | 8.6 с | 1.5× |
| cube volume, 800×500, 64 spp | 8.7 с | 11.0 с | 1.3× |

Чистый рендер (без ~4.5 с запуска GPU-процесса) на monkey 256 spp — **≈8×** быстрее
CPU; на мелких кадрах фиксированная стоимость запуска съедает выигрыш. Время GPU
включает ретраи из-за падений драйвера. Подробности — `IMPLEMENTED.md` §6.5.

## Что в репозитории

- `docs/08-gpu-parity-gfx803.md` — что реализовано и что осталось для полного
  переноса GPU-функций Cycles на старые RX (gfx803).

```
CyclesRx/
├── IDEA.md                     исходная мысль одной строкой
├── PLAN.md                     план работ (короткая версия)
├── docs/                       разведка, архитектура, стратегия, дорожная карта
│   ├── 01-recon.md             что реально на этой машине (измерено)
│   ├── 02-cycles-architecture.md  анатомия Cycles 5.3 и где живёт гейт
│   ├── 03-gpu-landscape.md     хронология «как gfx803 выпилили»
│   ├── 04-strategy.md          варианты + эксперименты + решение
│   ├── 05-roadmap.md           фазы P1–P6 и критерии приёмки
│   ├── 06-build-windows.md     как собирать (проверено частично)
│   └── 07-benchmarks.md        методика замеров
├── source/
│   ├── cycles-standalone-5.3.0/  Cycles standalone v5.3.0 (официальный релиз, распакован)
│   ├── cycles-in-blender-5.3.0/  intern/cycles из blender-5.3.0.tar.xz
│   └── upstream/               архивы релиза (MD5 сверен с download.blender.org)
├── reference/
│   ├── cycles-in-blender-2.93.18/  последний Cycles с OpenCL-бекендом
│   └── upstream/               архив 2.93.18 (MD5 сверен)
├── tools/
│   ├── probe/                  probe_opencl.c, probe_hip.c — разведка рантаймов
│   ├── exp-gfx803/             решающий эксперимент: gfx803 код-объект в драйверном HIP
│   ├── toolchain/              CMake 4.5.1, Ninja 1.13.2, LLVM/Clang 17.0.6
│   └── third_party/            OpenCL-заголовки, HIP-заголовки 5.7
├── patches/                    сюда пойдут патчи Cycles под gfx803
├── bench/                      сцены, скрипты, results.csv
└── notes/                      журнал разработки
```

## Быстрый старт

```bash
# 1. Сборка HIP-версии Cycles (≈15–20 мин)
work/build-hip.bat

# 2. Рендер на GPU (с повторами — драйвер gfx803 падает ~в половине запусков)
work/render-retry.bat work/cycles/examples/scene_cube_sky_hosek_wilkie.xml 32 800 500 build/tmp/sky.png

# 3. Рендер на CPU (эталон корректности)
work/build-cpu.bat
build/cpu/bin/cycles.exe --device CPU --samples 32 --width 800 --height 500 \
  --output build/tmp/sky_cpu.png work/cycles/examples/scene_cube_sky_hosek_wilkie.xml

# разведка рантаймов
tools/probe/probe_opencl.exe          # текстом: платформа, устройство, расширения
tools/probe/probe_opencl.exe --bench  # + микробенчмарк
tools/probe/probe_hip.exe             # что видит HIP-рантайм драйвера

# решающий эксперимент (нужен собранный gfx803 код-объект)
tools/toolchain/llvm17/bin/clang++.exe -x hip --offload-arch=gfx803 \
  --cuda-device-only -nogpuinc -nogpulib -O3 -c tools/exp-gfx803/hello.hip \
  -o tools/exp-gfx803/hello.hsaco
tools/exp-gfx803/host_hip_module.exe tools/exp-gfx803/hello.hsaco
```

Пересборка пробников: `tools/probe/build_probes.bat` (через cmd, см. `docs/06-build-windows.md`).

## Релиз, который скачан

| Артефакт | Версия | Проверка |
|---|---|---|
| Blender source | 5.3.0 (`download.blender.org/source/`) | MD5 `981f210e8d38a89df03a9def9cbc8ddf` — совпал |
| Cycles standalone | `v5.3.0` (тег `blender/cycles`) | commit `b3f6262640f1a2f2d10b55b6ffccbf310ce0f981` |
| Blender (референс) | 2.93.18 | MD5 `909715f19191be91cebf20b2462a8d6d` — совпал |

## Лицензии

- Cycles и код Blender — **Apache-2.0 / GPL-2.0+** (Cycles — Apache-2.0, приложение
  Blender — GPL). Форк Cycles допустим, распространять модифицированный Blender нужно
  с исходниками под GPL.
- Драйвер AMD, HIP-рантайм, OpenCL-стек — проприетарные, мы их не модифицируем и не
  распространяем, только используем через публичные API.
- Проект не связан с Blender Foundation и AMD.

## Дисклеймер

Это инженерный эксперимент на своём железе. Драйверный HIP-путь для gfx803 официально
не поддерживается AMD: рантайм `amdhip64.dll` 5.7 недетерминированно падает
(гонка в completion-пути) примерно в половине запусков, поэтому в проекте используется
рендер с повторами. Драйвер и его файлы не модифицируются.
