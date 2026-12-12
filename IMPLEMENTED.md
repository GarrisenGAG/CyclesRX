# CyclesRX — что реализовано

Состояние на 11 декабря 2026. Всё ниже — проверено запуском на этой машине
(RX 580 2048SP, gfx803, Windows 11 26200, драйвер 31.0.21925.1001).

**Коротко:** среда собрана, Cycles 5.3 рендерит на RX 580 через HIP-бекенд,
результат численно совпадает с CPU (расхождение ≤1/255 в единичных пикселях).
Ядерный код Cycles не переписывался — правки в апстриме укладываются в 4 патча.
Падения драйвера (~50 % запусков) обходятся хуком `release()` в шиме: функция
ищется по 48-байтному отпечатку в `.text` драйвера, статус пишется в
`%TEMP%\cyclesrx-hook.status`. Серия **300/300 процессов** завершилась с кодом 0
(0 падений, 0 падений на выходе). `work/render-retry.bat` остаётся аварийным
путём для чужих сборок драйвера, где отпечаток не совпал.

**Текущий статус по нерешённому** (сверено с `docs/12 §12`):

| Пункт | Статус |
|---|---|
| Стабильность | решено хуком; 300/300, 96/96 рендеров за 8 ч |
| Функции сцены | 18/18 проверок `verify_features.py`: текстуры, AOV, motion blur, волосы, point clouds, subdivision, shadow catcher, light tree, baking, light linking, компоузер, процедурные текстуры (7 узлов), **cryptomatte** |
| Объёмы | GPU быстрее CPU: 128 spp — 2,0×, 512 spp — 3,0× (320×200); проигрыш только на 32 spp из-за старта |
| Тени на плоских гранях | **исправлено 11 декабря**: смещение теневого луча (патч 0006) + инлайновый transparent-путь (0007); GPU = CPU (max 1/255 на единичных пикселях), куб — побайтово; прогоны детерминированы. Новая проверка `--only-shadow` |
| Утечка +44 МБ/ч | измерена; **12 декабря локализована**: порчен `slot[0]` массива детей в деструкторе `amdhip64+0x3BED90` (32-битный ноль в младшую половину). Путь «освободить ребёнка по vtable соседа» **проверен и отклонён** (121–123 кандидата, обратной ссылки нет) — остаётся COV4 или патч драйвера |
| Пересборка ядра при обновлении Blender | мета + отказ установщика; `-Rebuild` при наличии тулчейна; **12 декабря — CI**: `tools/cyclesrx/ci/kernel_job.py` + workflow `kernel-gfx803.yml` |
| Вьюпортный interop | **12 декабря**: рантайм проверен (300/300 циклов map, 4,4 мс → 0,03 мс на кадр 1080p); гейт снят в готовом `blender.exe` (`patch_blender_interop.py`, проверено: Cycles пишет «Using graphics interop»). Остаток — сторона Blender: на Vulkan-бэкенде ветка HIP-interop не реализована, на OpenGL `hipGraphicsGLRegisterBuffer(buf=42)` даёт rc=1 |
| OCIO в standalone CLI | **включён 12 декабря** (патч 0009): PNG/JPEG получают display-view transform; по пути найден баг — PNG писался сырым линейным |
| HIP-RT, мульти-GPU, GPU-денойз | недостижимо/не проверялось, записано в ограничения; вторая карта по-прежнему нужна для мульти-GPU |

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
| `scene_monkey.xml` (стекло + noise), 800×500, 32 spp | ✅ завершён, PNG записан |
| `scene_cube_sky_hosek_wilkie.xml`, 800×500, 32 spp | ✅ завершён, PNG записан |
| `scene_cube_sky_preetham.xml` | ✅ |
| `scene_caustics.xml` (стекло) | ✅ |
| `scene_cube_volume.xml`, `scene_world_volume.xml` | ✅ после патча 0005 |
| `scene_sphere_bump.xml` (displacement) | ✅ |
| `scene_osl_stripes.xml` | OSL в сборке отключён (`WITH_CYCLES_OSL=OFF`) — сцена рендерится без OSL |

**Корректность против CPU** (одинаковые сцены, один seed):

| Сцена | Расхождение GPU vs CPU |
|---|---|
| cube+sky hosek, 800×500, 1 spp | 38 пикселей из 400 000, максимум 1/255 |
| monkey flat, 160×100, 8 spp | 5 пикселей из 16 000, максимум 1/255 |

То есть GPU-рендер численно совпадает с CPU в пределах округления 8-битного PNG.

### 6.4 Нестабильность драйвера (важно)

На этой машине драйверный HIP 5.7 на gfx803 **недетерминированно роняет процесс**
примерно в половине запусков: AV внутри `amdhip64.dll+0x3a8d72`
(`lock xadd` по счётчику ссылок уже освобождённого объекта), в момент
`hipStreamSynchronize`/завершения ядра. Признаки:

- нет TDR (TdrDelay=8 c, событий 4101 нет) и нет IOMMU-фолтов у процесса;
- в стеке падения — кадр `ntdll` (threadpool), то есть гонка в completion-пути рантайма;
- смена stream (default/non-blocking/вообще без stream), контекста (свой/primary),
  API ожидания (stream/device/query-polling), синхронные vs асинхронные копии,
  задержки и кэп числа путей **не устраняют** падение;
- простые ядра в том же рантайме стабильны: 500 запусков hello-ядра и 100 запусков
  `kernel_gpu_integrator_reset` из большого модуля — без падений.

Вывод: это баг драйверного рантайма, а не шейдера/ядра Cycles.

**Обход найден и проверен (9 декабря).** Шим подменяет в памяти драйвера функцию
`release()` — ту, что падает на `lock xadd` по испорченному указателю. Функция
ищется по 48-байтному отпечатку в `.text` (на проверенной сборке — `+0x3A8D60`),
на входе проверяется указатель: если младший dword обнулён или страница не
читается, вызов пропускается. Серия **300/300 процессов** — код возврата 0;
негативный тест с испорченным отпечатком падает, то есть обход действительно
работает.

Заодно исправлено падение **на выходе** после успешного рендера: hipew освобождал
шим раньше, чем драйвер доигрывал teardown, и патч прыгал в освобождённую память.
Теперь шим закреплён в процессе (PIN), а при выгрузке байты `release()`
восстанавливаются.

Цена обхода измерена: 8-часовой соак (96 рендеров) дал **+44 МБ/ч** — примерно
32 пропуска на кадр по ~123 КБ; контрольный прогон на CPU — 0 МБ/ч. Для
1–2-часового рендера это +50–100 МБ, для суток — ~1 ГБ. Убирается только
патчем места порчи указателя (спайк C в `docs/plans`).

Для чужих сборок драйвера (отпечаток не совпал) остаётся аварийный путь —
повторный запуск рендера в отдельном процессе (`work/render-retry.bat`).

### 6.5 Производительность GPU против CPU

CPU-эталон: Xeon E5-2650 v2, 8 ядер / 8 потоков, 2.6 ГГц. GPU: RX 580 2048SP.
Время — полное время процесса (включая загрузку сцены и инициализацию Cycles);
для GPU в скобках — число попыток с учётом падений драйвера.

| Сцена | GPU | CPU | Ускорение |
|---|---|---|---|
| monkey flat, 1280×720, 256 spp | 10.7 с (1 попытка) | 48.8 с | **4.6×** |
| monkey flat, 800×500, 256 spp | 8.0 с (3 попытки) | 26.5 с | **3.3×** |
| cube+sky hosek, 800×500, 256 spp | 5.9 с (3 попытки) | 8.6 с | 1.5× |
| cube volume, 800×500, 64 spp | 8.7 с (1 попытка; замер до хука) | 11.0 с | 1.3× |
| monkey flat, 16×16, 1 spp | 4.7 с | 3.4 с | 0.7× |

Итоговая конфигурация: синхронные копии + поллинг `hipStreamQuery` + `hipStreamDefault`.

Факторы:
- фиксированная стоимость запуска GPU-процесса ≈4.5 с (загрузка модуля 4.6 МБ,
  инициализация 78 ядер) — на крошечных кадрах она перевешивает;
- чистый рендер (без запуска) на monkey 256 spp: GPU ≈2.8 с против CPU ≈23 с, то есть
  **≈8×**; на больших кадрах и высоких spp преимущество растёт;
- падение драйвера в среднем добавляет ~2 с (падает рано), это уже учтено в таблице.

### 6.6 Исправленный баг компиляции объёмов

`VolumeIntegrateState::albedo` был объявлен только под `#ifdef __DENOISING_FEATURES__`,
но используется безусловно в `volume_integrate_homogeneous`. На сборке без денойзинга
(наш gfx803-вариант) объёмные сцены не компилировались вовсе
(`no member named 'albedo'`). Исправлено патчем
`0005-volume-albedo-unconditional.patch`: поле объявлено всегда. После фикса объёмы и
world-volume рендерятся, world volume и bump/displacement совпадают с CPU
**пиксель-в-пиксель** (0 отличий на 16000 пикселей), cube volume — 50 пикселей
(0.31 %, максимум 42/255).

---

## 7. Что НЕ реализовано / известно сломано

1. **Нестабильность драйверного HIP на gfx803** (раздел 6.4): обходится хуком
   `release()` в шиме (поиск по отпечатку, статус в `%TEMP%\cyclesrx-hook.status`).
   На сборке драйвера, отличной от 10.0.3584.0, отпечаток может не совпасть —
   тогда установщик предупреждает, а рендер надо запускать через
   `work/render-retry.bat`. Это ограничение драйвера, а не Cycles.
2. **Сборка ядра без `-amdgpu-early-inline-all`** (функциональные вызовы в device-коде)
   на этом рантайме даёт **чёрный кадр** без ошибок. Рабочая конфигурация — только
   с оригинальными inline-флагами обёртки `hipcc`.
3. **Увеличение регистров (256 нитей / 128 VGPR)** не работает: ядро компилируется,
   но запуск падает (`Launch failed ... integrator_shade_surface`). Рабочая
   конфигурация — 1024 нити / 64 регистра, как в апстриме.
4. **Предкомпилированные fatbin'ы** не собираются: используется JIT, а он компилирует
   ядро ~3.5 минуты на каждый набор фич (~10 минут для volume-набора).
   Кэш — `build/hip/bin/cache/kernels/`.
5. **Вьюпортный interop** проверен на уровне API (12.12, `tools/cyclesrx/interop_probe.py`):
   регистрация PBO, map/unmap, данные в обе стороны, 300/300 циклов; цена копии
   кадра 1080p — 4,4 мс против 0,03 мс. Гейт в `blender.exe` снимается
   `patch_blender_interop.py` (обратимо), но вьюпорт получит interop только после
   правки на стороне Blender: Vulkan-бэкенд (по умолчанию) ветку HIP-interop не
   имеет, а на OpenGL драйвер отвечает `rc=1` на PBO, который отдаёт Blender.
6. **Blender с нашим Cycles не собран** — проверялось на standalone `cycles.exe`.
   Патчи лежат в `patches/cycles-gfx803/` и применимы к `intern/cycles` Blender 5.3.
7. **GPU-денойз (OIDN на HIP)** не поддерживается для gfx803; CPU-денойз работает штатно.
8. **OSL** отключён в этой сборке (`WITH_CYCLES_OSL=OFF`); OSL-сцены рендерятся без OSL.
9. **Linux-путь** не проверялся (там нужен ROCm-форк сообщества).

---

## 8. Как воспроизвести

```bat
rem сборка (один раз, ~15-20 минут)
work\build-hip.bat

rem рендер на GPU с повторами (драйвер gfx803 падает ~в половине запусков)
work\render-retry.bat work\cycles\examples\scene_cube_sky_hosek_wilkie.xml 32 800 500 build\tmp\sky.png

rem один запуск без повторов (для отладки)
work\test-hip.bat work\cycles\examples\scene_monkey_flat.xml 4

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
