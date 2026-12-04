# CyclesRX — что реализовано

Состояние на 1 декабря 2026. Всё ниже — проверено запуском на этой машине
(RX 580 2048SP, gfx803, Windows 11 26200, драйвер 31.0.21925.1001).

**Коротко:** среда собрана, Cycles 5.3 рендерит на RX 580 через HIP-бекенд.
Ядерный код Cycles не переписывался — правки в апстриме укладываются в ~100 строк
(4 патча). Остался один известный баг: падение на `sky_texture` в сочетании со
сложным шейдерным графом.

---

## 1. База: официальные исходники

| Что | Версия | Проверка |
|---|---|---|
| Blender source (`intern/cycles`) | 5.3.0, `download.blender.org/source/` | MD5 `981f210e…8dbf` сверен с официальным |
| Cycles standalone (`blender/cycles`) | тег `v5.3.0`, commit `b3f62626` | скачан с GitHub-зеркала |
| Blender 2.93.18 (референс последнего OpenCL-Cycles) | 2.93.18 | MD5 `909715f1…8d6d` сверен |

Разложено:

- `source/cycles-in-blender-5.3.0/` — `intern/cycles` из релиза 5.3.0 (для чтения/патчей);
- `source/cycles-standalone-5.3.0/` — standalone-репозиторий той же версии;
- `source/upstream/`, `reference/upstream/` — исходные архивы;
- `work/cycles/` — git-клон тега `v5.3.0`, в нём же собраны зависимости
  `lib/windows_x64` (коммит `4d04782`, ~1.8 ГБ, git-lfs).

Скрипт воспроизведения скачивания: `tools/download-sources.sh`.

---

## 2. Тулчейн, который умеет gfx803

Проблема: LLVM 18 выпилил кодогенерацию gfx803, а HIP SDK для Windows официально
собирает только RDNA+. Решение — HIP SDK 5.7.1 (внутри clang **17**, где gfx803 ещё
есть) плюс два обхода.

| Компонент | Где | Зачем |
|---|---|---|
| HIP SDK 5.7.1 (только ROCm-компоненты, **без драйвера**) | `C:\Program Files\AMD\ROCm\5.7` | clang 17, device-libs (`amdgcn/bitcode`), hipRTC |
| Заголовки STL от VS 17.8 | `tools/third_party/msvc-stl-1438/stl/inc` | MSVC STL 14.52 (VS 2026) несовместим с clang 17 (`error STL1000`) |
| Обёртка `hipcc` | `tools/toolchain/hipcc/` | в Windows-сборке clang нет `--genco`; обёртка превращает вызов hipcc в `clang++ -x hip --offload-arch=gfx803 --cuda-device-only -O2 -c` |
| LLVM/Clang 17.0.6 (GitHub) | `tools/toolchain/llvm17` | эксперименты вне SDK |
| CMake 4.5.1, Ninja 1.13.2 | `tools/toolchain/` | сборка Cycles |
| device-libs 5.7.1 (deb) | `tools/toolchain/deb-x/` | запасной источник `ocml/ockl` |

Установка SDK сделана **без установки драйвера**: из инсталлятора 7-Zip'ом вынуты
только MSI ROCm-компонентов (`ROCm_SDK_Core`, `Libs_Dev/RT`, `RTC_Dev/RT`) и
поставлены через `msiexec`. Рабочий Adrenalin не тронут.

Обёртка `hipcc` подключается к Cycles через `HIP_ROCCLR_HOME` (hipew ищет
`$HIP_ROCCLR_HOME/bin/hipcc` и запускает его через `perl`) — системные файлы не правятся.

---

## 3. Патчи к Cycles (весь диф — 4 файла)

| Патч | Что делает | Зачем |
|---|---|---|
| `0001-hip-allow-gfx8.patch` | `hipSupportsDevice()` разрешает gfx801/802/803 при `CYCLESRX_GFX8=1` | апстрим пускает только cc ≥ 10 (RDNA1) |
| `0002-cmake-hip-sdk-5-option.patch` | опция CMake `CYCLESRX_HIP_SDK_5` → `-DWITH_HIP_SDK_5` | Cycles 5.3 грузит `amdhip64_6.dll`, а драйвер даёт `amdhip64.dll` (HIP 5.7) |
| `0003-hip-skip-driver-version-check.patch` | в режиме gfx803 пропускается проверка «драйвер ≥ 6.2.41512» | иначе `Device driver outdated: HIP` |
| `0004-hip-launch-trace.patch` | трассировка запусков ядер по `CYCLESRX_TRACE_LAUNCH=1` | отладка: видно, на каком ядре падает |

Все отклонения — под env-флагами, поведение по умолчанию для поддерживаемых карт
не меняется.

Опции сборки, которые используются:

```
-DCYCLESRX_HIP_SDK_5=ON          # hipew5 + amdhip64.dll
-DWITH_CYCLES_DEVICE_HIP=ON
-DWITH_CYCLES_HIP_BINARIES=OFF   # JIT вместо предкомпилированных fatbin
```

---

## 4. Рабочая среда (скрипты)

| Файл | Что делает |
|---|---|
| `work/env.bat` | MSVC (`vcvars64`), CMake/Ninja в PATH, `HIP_ROOT_DIR`, `HIP_ROCCLR_HOME`, `CYCLES_KERNEL_PATH`, `CYCLES_HIP_ADAPTIVE_COMPILE=1`, `CYCLESRX_GFX8=1`, PATH со всеми DLL зависимостей |
| `work/build-hip.bat` | конфигурация + сборка Cycles с HIP → `build/hip/bin/cycles.exe` |
| `work/build-cpu.bat` | сборка CPU-варианта (эталон корректности) |
| `work/test-hip.bat` | смоук-рендер на GPU |
| `work/README.md` | порядок работы и таблица «симптом → причина» |

---

## 5. Инструменты разведки и экспериментов

| Файл | Назначение |
|---|---|
| `tools/probe/probe_opencl.c` | перечисление платформ/устройств OpenCL, расширения, микро-бенчмарк FMA (собирается `build_probes.bat`) |
| `tools/probe/probe_hip.c` | что видит HIP-рантайм драйвера (устройства, память, версия) |
| `tools/exp-gfx803/hello.hip` + `host_hip_module.c` | **решающий эксперимент**: загрузка и запуск gfx803 код-объекта через драйверный HIP без ROCm |
| `tools/exp-gfx803/math_test.hip` | проверка device-libs (`sinf/expf/powf`) на gfx803 |
| `tools/toolchain/hipcc/` | perl-заглушка + `hipcc.py` — hipcc-совместимая обёртка для Cycles |

---

## 6. Измеренные результаты

### 6.1 Рантаймы

| Проверка | Результат |
|---|---|
| OpenCL 2.0 (AMD-APP 3584.0) видит карту | `Ellesmere`, 32 CU, 8 ГБ, `cl_khr_subgroups`, `cl_khr_fp16`, SPIR-V нет |
| Компиляция тривиального OpenCL-ядра | 51 мс |
| FMA-цикл fp32 (1M float4 × 64) | 0.512 мс → **1048.7 GFLOP/s** |
| HIP-рантайм драйвера | `amdhip64.dll 5.7` (50731541), 1 устройство, 8 ГБ |
| Загрузка/запуск gfx803 код-объекта (LLVM 17, без ROCm) | `hipModuleLoadData` → OK, результат `42.0` |
| Математика device-libs на gfx803 | `expf+powf+sinf` → `2.378147`, верно |

### 6.2 Сборка ядра Cycles

| Параметр | Значение |
|---|---|
| Компиляция `kernel/device/hip/kernel.cpp` под gfx803 | **OK**, ~3 мин 17 с |
| Размер код-объекта | 5.3 МБ (bundle) |
| Точек входа загружено драйвером | **78** (`kernel_gpu_*`) |
| Загрузка модуля | `hipModuleLoadData` → OK |

### 6.3 Рендер (`build/hip/bin/cycles.exe --device HIP`)

| Сцена | Результат |
|---|---|
| `scene_cube_surface.xml`, 64×64, 1 spp | ✅ завершён |
| `scene_monkey.xml` с плоским фоном, 160×120, 4 spp | ✅ завершён, PNG записан |
| `scene_cube_surface.xml` + `sky_texture` hosek_wilkie, 160×100, 2 spp | ✅ завершён, PNG записан |
| `scene_cube_surface.xml` + `sky_texture` preetham | ❌ падение на `SHADE_BACKGROUND` (kernel=8) |
| `scene_monkey.xml` + `sky_texture` hosek_wilkie | ❌ падение на `SHADE_BACKGROUND`, воспроизводится стабильно |

---

## 7. Что НЕ реализовано / известно сломано

1. **Падение на процедурном небе + сложный шейдер** (описано выше).
   Локализовано до ядра `SHADE_BACKGROUND`; исключены: загрузка модуля, device-libs,
   уровень оптимизации, флаги инлайна. Минимальные репро лежат в
   `work/cycles/examples/scene_cube_sky_*.xml`.
2. **Предкомпилированные fatbin'ы** не собираются: используется JIT, а он компилирует
   ядро ~3.5 минуты на каждый набор фич. Кэш — `build/hip/bin/cache/kernels/`.
3. **Вьюпортный interop** (показ рендера в окне Blender) не делался — только headless.
4. **Blender с нашим Cycles не собран** — проверялось на standalone `cycles.exe`.
5. **GPU-денойз (OIDN на HIP)** не поддерживается для gfx803; CPU-денойз работает штатно.
6. **Linux-путь** не проверялся (там нужен ROCm-форк сообщества).

---

## 8. Как воспроизвести

```bat
rem сборка (один раз, ~15-20 минут)
work\build-hip.bat

rem рендер на GPU
work\test-hip.bat

rem трассировка запусков ядер (диагностика)
set CYCLESRX_TRACE_LAUNCH=1
work\test-hip.bat
```

Из git-bash то же самое:

```bash
MSYS2_ARG_CONV_EXCL='*' cmd.exe /c "C:\Users\gxcea\Projects\Clang\CyclesRx\work\build-hip.bat"
```

Проверка, что тулчейн жив (≈3.5 минуты):

```bash
python tools/toolchain/hipcc/hipcc.py --offload-arch=gfx803 --genco \
  work/cycles/src/kernel/device/hip/kernel.cpp -o build/tmp/k.hsaco
tools/exp-gfx803/host_hip_module.exe build/tmp/k.hsaco kernel_gpu_integrator_intersect_closest
```

---

## 9. Структура проекта

```
CyclesRx/
├── README.md, PLAN.md, IMPLEMENTED.md   обзор, план, этот отчёт
├── docs/                                01-recon … 07-benchmarks
├── source/                              официальные исходники (5.3.0, standalone, upstream)
├── reference/                           Blender 2.93.18 — последний OpenCL-Cycles
├── work/                                git-клон Cycles + скрипты сборки и env
├── tools/
│   ├── probe/                           пробники OpenCL/HIP
│   ├── exp-gfx803/                      решающие эксперименты (загрузка код-объектов)
│   ├── toolchain/                       CMake, Ninja, LLVM 17, HIP SDK-обвязка, hipcc
│   └── hip-shim/                        заглушки заголовков (черновики, не нужны для сборки)
├── patches/cycles-gfx803/               4 патча
├── build/hip/bin/cycles.exe             собранный Cycles с HIP
├── bench/results.csv                    замеры
└── notes/journal.md                     журнал разработки
```

---

## 10. Лицензии и оговорки

- Cycles и код Blender — Apache-2.0 / GPL-2.0+; форк допустим, распространение
  модифицированного Blender — с исходниками под GPL.
- Драйвер AMD, HIP-рантайм и OpenCL-стек — проприетарные; используются через публичные
  API, не модифицируются и не распространяются.
- Драйверный HIP-путь для gfx803 официально не поддерживается AMD: стабильность не
  гарантирована, возможны падения рендера и TDR.
- Проект не связан с Blender Foundation и AMD.

---

## 11. Следующие шаги

1. Разобрать падение `SHADE_BACKGROUND` (минимальные репро уже есть).
2. Снизить время JIT: собрать fatbin'ы под gfx803 на этапе сборки
   (`WITH_CYCLES_HIP_BINARIES=ON` + `CYCLES_HIP_BINARIES_ARCH=gfx803`).
3. Собрать Blender 5.3 с нашим Cycles и проверить рендер из UI.
4. Прогнать матрицу корректности P3 (материалы, объёмы, SSS, passes) против CPU.
5. Замеры производительности против Blender 2.93 OpenCL.
