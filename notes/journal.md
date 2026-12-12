# Журнал разработки

## 2026-12-01 — сессия 1: разведка и база

Сделано:

1. Скачан официальный релиз:
   - `blender-5.3.0.tar.xz` с download.blender.org, MD5 сверен с официальным
     `981f210e8d38a89df03a9def9cbc8ddf`.
   - `cycles-v5.3.0.tar.gz` из тега `blender/cycles` (commit `b3f62626`).
   - `blender-2.93.18.tar.xz` (референс последнего OpenCL-бекенда), MD5 сверен.
2. Разложена структура: `source/`, `reference/`, `tools/`, `docs/`, `patches/`, `bench/`.
3. Собран тулчейн: CMake 4.5.1, Ninja 1.13.2, LLVM/Clang 17.0.6 (для gfx803).
4. Написаны и прогнаны пробники (`tools/probe`):
   - OpenCL 2.0 AMD-APP 3584.0: Ellesmere, 32 CU, 8 ГБ, subgroups, fp16, без SPIR-V;
     тривиальное ядро собирается за 51 мс, FMA-цикл даёт 1048.7 GFLOP/s.
   - HIP 5.7 из драйвера: видит RX 580, 8 ГБ.
5. **Решающий эксперимент** (`tools/exp-gfx803`): clang 17 собрал код-объект под gfx803,
   драйверный HIP-рантайм его загрузил и выполнил — `42.0`. Гипотеза «HIP-путь жизнеспособен»
   подтверждена.
6. Попытка собрать полный `kernel/device/hip/kernel.cpp` под gfx803 упёрлась в хостовый
   STL (`hip_fp16.h` → `<algorithm>` → MSVC STL). Это ожидаемо: нужен device-libc++/
   полноценный HIP SDK. Зафиксировано как задача P1.

Вывод сессии: идём HIP-мостом (вариант A), OpenCL-бекенд — резерв.

## Следующая сессия

- Поставить HIP SDK 5.7.1 (или собрать device-libs под gfx803) → P1.
- Параллельно собрать Cycles standalone в CPU-конфигурации.

## 2026-12-01 — сессия 2: рабочая среда (P1 закрыт)

Сделано:

1. `work/cycles` — git-клон тега `v5.3.0` для патчинга.
2. Зависимости: `git submodule update ... lib/windows_x64` (git-lfs, ~2 ГБ, качается).
3. Собран тулчейн gfx803:
   - HIP SDK 5.7.1 (скачан 1.26 ГБ, распакован 7-Zip'ом, поставлены только MSI
     ROCm-компонентов: SDK Core, Libs Dev/RT, RTC Dev/RT — **без драйвера**,
     чтобы не ломать рабочий Adrenalin 31.0.21925.1001);
   - MSVC STL от VS 17.8 (`microsoft/STL` тег `vs-2022-17.8`) — обход `error STL1000`;
   - device-libs из `rocm-device-libs` 5.7.1 (deb распакован питоном, `ar` нет).
4. Написана `tools/toolchain/hipcc/` — обёртка hipcc для Cycles (JIT).
5. **Полное ядро Cycles собрано под gfx803** (5.3 МБ, 3м17с) и **загружено драйвером**
   (`hipModuleLoadData` + `hipModuleGetFunction("kernel_gpu_integrator_intersect_closest")`).
6. Патч `patches/cycles-gfx803/0001-hip-allow-gfx8.patch` — гейт `hipSupportsDevice`.

Открыто: дождаться `lib/windows_x64` и собрать Cycles с `WITH_CYCLES_DEVICE_HIP=ON`.

## 2026-12-01 — сессия 2 (продолжение): первый GPU-рендер

- Добавлены патчи `0002` (опция `CYCLESRX_HIP_SDK_5`), `0003` (пропуск проверки
  версии драйвера в режиме gfx803), `0004` (трассировка запусков ядер).
- Добавлен `CYCLES_KERNEL_PATH=<work/cycles/src>` — иначе JIT не находит исходники.
- Обёртка hipcc: добавлены `-amdgpu-early-inline-all`/`-amdgpu-function-calls=false`
  (как в штатном hipcc), STL от VS 17.8, `--cuda-device-only`.
- Рендер пошёл: куб — ок, обезьяна с плоским фоном — ок (4 spp).
- Найден баг: `sky_texture` (hosek_wilkie) роняет процесс на ядре `SHADE_BACKGROUND`.
  Всё остальное (стекло, noise, glossy, BVH, split-ядра) работает.

## 2026-12-01 — финал сессии

Итог: среда готова, GPU-рендер идёт. Работает: куб, куб+небо hosek, обезьяна с
плоским фоном. Падает: обезьяна+небо (стабильно), куб+небо preetham. Диагноз —
мисскомпиляция gfx803 в ветке sky/BSDF, лечится отдельным разбором (P3).

Что оставлено готовым к работе:
- `work/env.bat` + `work/build-hip.bat` + `work/test-hip.bat`
- `CYCLESRX_TRACE_LAUNCH=1` — трассировка запусков ядер (патч 0004)
- патчи 0001–0004 в `patches/cycles-gfx803/`
- тулчейн: HIP SDK 5.7.1 + STL VS 17.8 + `tools/toolchain/hipcc/`

## 2026-12-04 — сессия 3: доведение до реального результата

1. Воспроизведён «баг SHADE_BACKGROUND»: процесс падает с 0xC0000005 внутри
   `amdhip64.dll+0x3a8d72` (`lock xadd` по счётчику ссылок освобождённого объекта).
   Падение происходит на `hipStreamSynchronize` после запуска ядра.
2. Исключены как причина: stream (default/non-blocking/без stream), контекст
   (свой/primary), API ожидания (stream/device/query-polling), синхронные копии,
   задержки, кэп числа путей, флаги инлайна, размер сцены. Падение недетерминированное:
   4–6 из 10 запусков **любой** сцены, включая 16×16.
3. Простые ядра в том же рантайме стабильны: 500 запусков hello-ядра и 100 запусков
   `kernel_gpu_integrator_reset` из большого модуля Cycles — без падений. Это гонка
   драйверного рантайма HIP 5.7 на gfx803, не код Cycles.
4. Найден рабочий обход: повторный запуск рендера в отдельном процессе
   (`work/render-retry.bat`). При ~50 % успеха одной попытки 5–10 попыток дают
   результат; падение всегда в начале рендера.
5. Корректность проверена против CPU: cube+sky 800×500 1 spp — 38 из 400 000
   пикселей отличаются, максимум на 1/255; monkey flat 160×100 8 spp — 5 из 16 000,
   максимум 1/255.
6. Исправлены ошибки инфраструктуры: `.bat` с LF-переводами строк ломали блоки
   `if (...)` в cmd.exe; в `build-hip.bat` `)` в тексте `echo ... (CYCLESRX_HIP_SDK)`
   преждевременно закрывала блок — теперь скрипт реально проверяет SDK.
7. Важно: сборка ядра без `-amdgpu-early-inline-all` (функциональные вызовы)
   даёт **чёрный кадр** без ошибок — рабочая только оригинальная конфигурация обёртки.

## 2026-12-04 — сессия 3 (продолжение): функции и скорость

1. Найден и исправлен баг компиляции объёмов: `VolumeIntegrateState::albedo` был
   объявлен только под `#ifdef __DENOISING_FEATURES__`, а используется безусловно.
   На сборке без денойзинга volume-сцены не компилировались. Патч
   `0005-volume-albedo-unconditional.patch`; после него cube volume и world volume
   рендерятся, world volume и bump/displacement совпадают с CPU пиксель-в-пиксель.
2. CPU-эталон собран: `build-cpu.bat` починен (явный ZLIB и `cl` вместо clang++ из
   dpcpp-зависимостей). Xeon E5-2650 v2, 8C/8T.
3. Замеры (полное время процесса): monkey 1280×720 256 spp — GPU 9.9 с против
   CPU 48.8 с (**4.9×**); 800×500 256 spp — 7.5 против 26.5 (3.5×); sky 800×500
   256 spp — 5.5 против 8.6 (1.6×); cube volume 800×500 64 spp — 8.4 против 11.0
   (1.3×). Чистый рендер monkey — ≈8×, но фиксированные ~4.5 с запуска GPU-процесса
   на мелких кадрах делают его медленнее CPU.
4. Попытка ускорить ядра (256 нитей, 128 VGPR вместо 1024/64) провалилась:
   ядро компилируется, но запуск падает с `Launch failed ... integrator_shade_surface`.
   Откат к 1024/64.
5. Важная особенность сборки: JIT-хэш ядра считается по ВСЕМУ `CYCLES_KERNEL_PATH`
   (= `work/cycles/src`), поэтому правка любого host-файла (например, `queue.cpp`)
   инвалидирует кэш ядер и следующий рендер заново компилирует ядро 3.5 мин
   (volume-набор — ~10 мин). Для ускорения итераций хэш нужно считать по
   `src/kernel` (+ `src/util`), но это отдельная правка и ещё одна инвалидация кэша.
6. Проверяется гипотеза о гонке в драйверном staging pageable-памяти: копии идут
   через собственный pinned-буфер (`hipHostMalloc`) + async-копия и синхронизация
   в `hip_stream_`. Если частота падений упадёт — это универсальный фикс.
7. Матрица проверки (work/test-gpu-matrix.sh, 160×100, 8 spp): 8 из 9 сцен прошли
   (surface, monkey, sky hosek/preetham, caustics, bump, world volume, OSL-сцена),
   cube_volume падал 8/8 при 160×100, но 16×16 1 spp проходит — падение зависит от
   объёма загружаемых данных (большая VDB-текстура).
8. Вывод: асинхронные копии (threadpool драйвера) роняют amdhip64 на объёмных
   сценах. Возвращены синхронные hipMemcpyHtoD/DtoH + поллинг hipStreamQuery в
   synchronize(); это уже давало 6/6 на monkey в прошлой сессии.
9. Грабли: cmd.exe не принимает `build/hip/bin/cycles.exe` (прямые слэши) как
   команду — только `build\hip\bin\cycles.exe`; в тестовых скриптах путь к exe
   должен быть с обратными слэшами.
10. Ключевая правка: поток ядер создаётся с `hipStreamDefault`, а не `NonBlocking`.
    Синхронные hipMemcpyHtoD/DtoH идут через null-stream; при non-blocking потоке
    они не упорядочены с запусками ядер — отсюда гонки и падения (особенно на
    объёмных сценах с большими загрузками VDB). Рабочая конфигурация прошлой
    сессии была именно hipStreamDefault.
11. Итоговая конфигурация HIP-очереди (патч 0004 пересобран):
    - hipStreamDefault вместо NonBlocking;
    - синхронные hipMemcpyHtoD/DtoH в copy_to/from_device;
    - synchronize() через поллинг hipStreamQuery.
    Частота падений остаётся ~50 % на всех сценах, включая volume (4/8 успешных
    при одинаковых модулях). Модули, скомпилированные в разное время, побайтово
    идентичны (md5 a5233ec7...), значит падение — гонка драйвера, не код ядра.
    Рабочий обход — повтор процесса (work/render-retry.bat, work/test-gpu-matrix.sh).

---

## 11 декабря 2026: тени — причина найдена частично, есть рабочая правка

**Дефект не в shadow_all.h, как считалось 10 декабря.** Опыты (bench/probe2.py,
probe6.py, rx_pngstat.py; 1 spp, HIP включается явно):

| Сцена | GPU vs CPU |
|---|---|
| сглаженная сфера | **побитово совпадает** |
| плоская (flat) сфера | чёрная (mean 0.0003 против 0.030) |
| плоская плоскость, size=2 | **побитово совпадает** |
| плоскость size=5 / 10 | рябь: часть пикселей чёрная (58–87 %), часть яркая |
| плоскость size=20 | **побитово совпадает** |
| куб (size=2), до правки | чёрный |
| куб, после правки | **побитово совпадает** |

С `light.use_shadow=False` ЛЮБАЯ из этих сцен на GPU совпадает с CPU побитово —
значит камера, материалы, сэмплирование света и shade_shadow исправны, ломается
только результат `scene_intersect_shadow`.

**Что уже сделано и лежит в репозитории:**
- `patches/cycles-gfx803/0006-shadow-ray-offset-flat.patch` — для плоских
  (несглаженных) треугольников теневой луч стартует со смещением по геометрической
  нормали: `P += Ng * 1e-4f * (1 + len(P))`. Правка внесена и в
  `work/cycles/src/kernel/light/sample.h`, и в исходники установленного Blender.
- Ядро с этой правкой собрано и **установлено** в Blender
  (`.../cycles/lib/kernel_gfx803.fatbin.zst`, 17:12). Куб и мелкие плоскости
  стали побитово равны CPU, крупные — нет (остаточная «рябь»).
- В приёмку добавлена проверка `shadow_direct` в `verify_features.py`
  (`--only-shadow`): плоскость + точка, GPU vs CPU, падает при потере прямого света.

**Где остановились.** Собран (но не досчитан — остановлен перед перезагрузкой)
диагностический вариант ядра: в `kernel/integrator/intersect_shadow.h` режимы
выбираются через `scene.cycles.transparent_max_bounces`:
30 — сток, 31 — фиксированная visibility (не читать `shadow_path.flag` из стейта),
33 — «никогда не перекрыто» (контроль), 34 — принудительный transparent-путь.
Скрипт: `bench/dbg_matrix.sh` (гоняет 30/31/33/34 на probe4 при свете сверху).

**Следующий шаг после перезагрузки:**
1. `python tools/cyclesrx/build_kernel.py --blender "C:/Program Files (x86)/Steam/steamapps/common/Blender" --out build/tmp/kernel_gfx803_dbg.fatbin.zst`
   (~9 мин), скопировать в `.../cycles/lib/kernel_gfx803.fatbin.zst`.
2. `bash bench/dbg_matrix.sh 5` — сравнить с `bench/rx_p4_5_cpu.png`.
   - 33 совпал с CPU → проводка исправна, виноват результат `scene_intersect`;
   - 31 совпал → виновато чтение `shadow_path.flag` из стейта (visibility);
   - 34 совпал → виноват noinline-вариант обхода (`traversal.h`), лечится
     принудительным инлайном или transparent-путём.
3. По результату — финальная правка (без диагностических веток) и пересборка.
4. После правки ядра профиль обязан остаться: `CUEW initialization failed` —
   это CUDA-загрузчик, к HIP не относится (записано в README комплекта).

### Итог дня (11 декабря, вечер)

- **Тени исправлены** — режим 34 (`transparent`-путь) дал побитовое совпадение с
  CPU; финальные патчи `0006` + `0007`, ядро `shfix2` установлено, приёмка 17/17.
- **GPU-денойз закрыт как невозможный:** в `OpenImageDenoise_device_hip.dll`
  прошиты только gfx902/909/90c и RDNA+; gfx803 отвергается, флаг
  `denoising_use_gpu` тихо откатывается на CPU.
- **Процедурные текстуры:** добавлена проверка `--only-procedural`
  (wave/voronoi/magic/brick/checker/noise) — GPU vs CPU, mean 3e-6.
- **Объёмы:** замер Blender-сцены — 128 spp 2,0×, 512 spp 3,0× в пользу GPU;
  32 spp медленнее из-за старта. Прежняя цифра 1,3× была из standalone-сборки.
- Комплект пересобран: `dist/CyclesRX-0.2.1.zip`, ядро внутри совпадает с
  установленным (sha256 `cd2926aa…`).
- **Вьюпорт проверен живьём** (`viewport_check.py`, GUI): Rendered + GPU,
  16 spp, куб освещён правильно, splash закрылся за 5 попыток (`splash=0`),
  после прогона драйвер `Status: OK` — Code 31 не повторился.

### 11 декабря, вечер: чёрное окно GUI Blender (не наш дефект)

Пользователь запустил Blender из Steam — окно есть, клиентская область чёрная.
Разбор:
- `blender --version` → 5.3.1, sha256 `EC3F3C8B…` — та же сборка, что и мета ядра;
- внутри Blender UI **рендерится** (`bpy.ops.screen.screenshot` из
  `viewport_check.py` даёт нормальный кадр), но на экран не презентится;
- проверено и не помогло: minimize/restore + resize + redraw, перезапуск DWM,
  `--gpu-backend vulkan`, `--gpu-backend opengl` (контекст создаётся: «AMD RX 580
  4.6.0 Core Profile», ошибок WGL нет), удаление шима `amdhip64_6.dll` из папки —
  всё равно чёрное окно;
- GPU `Status: OK`, `ConfigManagerErrorCode 0`, загрузка низкая.

Вывод: сломан путь present (окно не получает кадр), это состояние драйвера/вывода
на этой машине, а не комплект CyclesRX. Лечение — перезагрузка; если повторится:
отключить HAGS/MPO (`OverlayTestMode=5`) или переустановить драйвер. Шим и ядро
на месте (sha256 совпадают), headless-рендер по-прежнему совпадает с CPU.

### 12 декабря: закрытие списка после 1.0 (interop, OCIO, CI, cryptomatte)

Список из шести пунктов разобран по фактам, а не по оценкам.

**Interop.** `tools/cyclesrx/interop_probe.py` (скрытое окно + WGL-контекст на том
же GL-драйвере): `hipGLGetDevices` → device 0; `hipGraphicsGLRegisterBuffer` →
ok; map → mapped ptr `0x404000000` (16 МБ) → unmap; данные сходятся GPU→GL и
GL→GPU; 300/300 циклов map/write/unmap без ошибок; текстурный путь
(`RegisterImage` + `SubResourceGetMappedArray`) тоже ok. Цена кадра 1080p RGBA:
копия D2H+H2D 4,3–4,8 мс, map+ptr+unmap 0,03 мс. В апстриме путь выключен
`return false` в `HIPDevice::should_use_graphics_interop` (баг драйвера 21.40,
#92972) — патч `0008` снимает гейт под `CYCLESRX_HIP_GL_INTEROP=1`; действует
только в пересобранном Blender, потому что display-driver в `blender.exe`.
Оценка «2–4 недели на PBO» не понадобилась: писать нечего, код живой.

**OCIO.** Пункт оказался не «выключен флагом», а сломан: в
`app/oiio_output_driver.cpp` в `detect_known_colorspace()` всегда передавался
`is_float=true`, а `file_format` в этой версии игнорируется — функция возвращала
`scene_linear`, и PNG писался сырыми линейными значениями (проверено: PNG = EXR,
max 0.0020). Патч `0009`: байтовые форматы определяются по `format_name()`,
применяется `DisplayViewTransform` (`CYCLESRX_OCIO_CONFIG` +
`OCIO::SetCurrentConfig`), без конфига — gamma 1/2.2. Проверка: PNG(OCIO, view
Standard) против `srgb(EXR)` — max 0.0020, 0.00 % пикселей > 1.5/255; PNG
(`CYCLESRX_OCIO=0`) против `gamma(EXR)` — max 0.0020; две ветки различаются на
39 % пикселей. Заодно убрана ловушка «disabled»-конфига OCIO (null scene_linear
ронял запись в 0-байтный файл).

**CI.** `tools/cyclesrx/ci/kernel_job.py` (мета → сборка → установка → проверки →
упаковка → `manifest.json`) и `.github/workflows/kernel-gfx803.yml`
(`workflow_dispatch`, ежедневный `schedule`, `repository_dispatch`), раннер — эта
же машина (`self-hosted, windows, x64, gfx803`). Локальный прогон:
`shadow_direct=OK`, rc=0, 8.2 с, `manifest.json` с sha256 ядра.

**Cryptomatte.** Новая проверка `--only-cryptomatte` (компоузер
`CryptomatteV2` → мат объекта): mean куб 0.2131 / сфера 0.1735, GPU против CPU
`max=0.0000`, пересечение матов 0 %. Полный прогон `verify_features.py` — 18/18 OK.

**Остальное.** Мульти-GPU: `hipGetDeviceCount` = 1, второй карты нет — пункт
непроверяем на этой машине. Бандл-тулчейн: после CI не нужен (плюс +200 МБ и
лицензия AMD), решение — не делаем.

**Шим.** Диагностика `CYCLESRX_HIP_HOOK_DIAG=1` (версия 1.1) локализовала утечку:
`release()` зовут из деструктора `amdhip64+0x3BED90`, в массиве детей порчен
`slot[0]` (`0x<hi32>00000000`), `slot[1]` валиден — подробности в `docs/12 §0.2`.

### 12 декабря, вечер: CI поймала три дефекта в себе (и один в патчах)

Полный прогон `kernel_job.py --force` сначала дал `shadow_direct=FAIL` (mean 0.214)
на свежесобранном ядре. Разбор:

- `build_kernel.py` собирал исходники Blender **без** kernel-патчей: `0005/0006/0007`
  лежат в `patches/cycles-gfx803`, но никто их не накладывал. Это же объясняет,
  почему `dist` мог незаметно получить «чистое» ядро;
- попытка лечить через `git apply` провалилась молча: наши патчи в LF, исходники
  Blender в CRLF, а внутри рабочего дерева git трактует пути от корня репозитория
  и пропускает несовпавшие, возвращая 0. Проверено: `git apply` не меняет ни один
  файл;
- рабочий путь — свой накладыватель (`apply_unified_patch` в `build_kernel.py`):
  контекст сравнивается без хвостовых пробелов/CR, EOL файла сохраняется. Сверен
  с `patch -p2 -l -N`: результат побайтово совпал на всех трёх патчах;
- мета была `blender_version=unknown` — джоба не передавала `--blender`;
- `verify_features.py` принимает один `--only-*` за запуск, поэтому
  `--only-shadow --only-cryptomatte` молча терял вторую проверку — джоба теперь
  запускает каждую проверку отдельным процессом.

Итог: `--force` даёт `shadow_direct=OK`, `cryptomatte=OK`, ядро
`sha256 cd2926aa76e3…` — **побайтово совпало с эталонным комплектом**. Дистрибутив
перепакован этим ядром (в `dist/ci` и `dist/CyclesRX` одинаковый файл, мета с
`source_patches` и `blender_exe_sha256`).

### 12 декабря, поздний вечер: interop в бинаре и приговор пути B

**Interop.** Гейт `HIPDevice::should_use_graphics_interop` в 5.3 скомпилирован
как «всегда false» (апстримный `return false` стоит до детекта, MSVC выбросил
мёртвый код; функция — 0x4E байт). Снял его в бинаре:
`tools/cyclesrx/patch_blender_interop.py` (сигнатура, обратимо, `--revert`).
Проверка: Cycles в логе переключается с `Using naive GPU display update.` на
`Using graphics interop GPU display update.`

Дальше — две находки:
1. Blender 5.3 здесь работает на **Vulkan**-бэкенде (`gpu.platform.backend_type_get()`),
   а ветка `VULKAN` в `HIPDeviceGraphicsInterop` — TODO: интероп не включается.
   С `--gpu-backend opengl` включается.
2. В шиме теперь логируются interop-вызовы, и видно: `hipGraphicsGLRegisterBuffer(buf=42
   flags=0) -> rc=1`. Тот же вызов из `interop_probe.py` работает и с immutable
   буфером, и из другого потока без current-контекста — то есть рантайм не
   виноват, драйвер не принимает ресурс, который отдаёт Blender.

**Утечка.** Путь B («освободить ребёнка по vtable соседа») реализован в шиме
(`CYCLESRX_HIP_LEAK_FIX=1`) и **отклонён по данным**: 121–123 кандидата с той же
vtable и refcount 1, обратной ссылки на контейнер у соседа нет — однозначного
кандидата не существует, `recovered=0`. Остаётся COV4 или патч драйвера.
