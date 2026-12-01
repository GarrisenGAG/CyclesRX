# Дорожная карта

Формат: фаза → задачи → критерий приёмки. Фазы идут последовательно, но P1 можно вести
параллельно с подготовкой сборки в P2.

---

## P0. База (сделано)

- [x] Скачан официальный релиз: Blender 5.3.0 source (MD5 сверен) + Cycles standalone `v5.3.0`
- [x] Скачан референс: Blender 2.93.18 (последний Cycles с OpenCL)
- [x] Разложено по папкам (`source/`, `reference/`, `tools/`, `docs/`, `patches/`, `bench/`)
- [x] Разведка железа и рантаймов (`tools/probe`) — `docs/01-recon.md`
- [x] Разбор архитектуры Cycles 5.3 (`docs/02-cycles-architecture.md`)
- [x] Ключевой эксперимент: драйвер исполняет gfx803 код-объект (`tools/exp-gfx803`)
- [x] Локальный тулчейн: CMake 4.5.1, Ninja 1.13.2, LLVM/Clang 17.0.6

---

## P1. Тулчейн, умеющий gfx803

Цель: получить компилятор, который собирает **реальное ядро Cycles** (с `sinf`, `powf`,
`__shfl`) в код-объект gfx803, и device-libs, которые при этом линкуются.

### Вариант P1-A — HIP SDK 5.7.1 для Windows (быстрый)

Внутри — LLVM 15/16, где gfx803 ещё есть.

1. Скачать и поставить HIP SDK 5.7.1 с amd.com (нужны права администратора, EULA).
2. Проверить:
   ```
   "C:\Program Files\AMD\ROCm\5.7\bin\clang++.exe" --offload-arch=gfx803 --genco -x hip ... kernel.cpp -o test.fatbin
   ```
   Если ответ `unknown architecture` — вариант отпадает, идём в P1-B.
3. Проверить, что в `...\ROCm\5.7\lib\amdgcn\bitcode` device-libs собираются/линкуются
   под gfx803 (в идеале — файлы есть; если нет — P1-B для device-libs).

### Вариант P1-B — свой LLVM 17 + device-libs (надёжный)

1. Собрать llvm-project 17.0.6 с `-DLLVM_TARGETS_TO_BUILD=AMDGPU` (у нас уже есть
   готовый x86-clang 17, но нужен `llc`/`clang` с AMDGPU — в Windows-сборке LLVM он есть
   по умолчанию: проверить `llc --version | grep amdgcn`).
2. Собрать device-libs (ocml/ockl/oclc) из `ROCm/llvm-project` (ветка `amd-staging`) или
   `amd/device-libs` под gfx803 нашим clang 17.
3. Обернуть всё в `hipcc`-скрипт: `--offload-arch=gfx803 --genco -I <device-libs>/...`.

### Вариант P1-C — тонкий shim HIP-заголовков (если A и B упрутся)

Заменить `hip/hip_runtime.h` + `hip/hip_fp16.h` на минимальный набор объявлений
(`threadIdx`, `blockIdx`, `blockDim`, `gridDim`, `__shfl`, `__ballot`, `__syncthreads`),
которые clang для amdgcn умеет превращать во встроенные функции. Полезно как «аварийный
выход», потому что полностью убирает зависимость от ROCm.

### Критерий приёмки P1

- `kernel/device/hip/kernel.cpp` компилируется под gfx803 без `--nogpulib`
  (то есть device-libs на месте).
- В код-объекте нет неразрешённых символов `__ocml_*`/`__ockl_*`:
  `llvm-nm kernel_gfx803.fatbin` (или `llvm-objdump -t`).
- Наш загрузчик `tools/exp-gfx803/host_hip_module.exe` грузит **этот** код-объект
  (функция `kernel_gpu_path_trace` находится через `hipModuleGetFunction`).

---

## P2. Минимальный живой бекенд (первое изображение)

1. Патчи (в `patches/`, отдельными `.patch`-файлами):
   - `device/hip/util.h`: `hipSupportsDevice()` — разрешить `8.0` (gfx803) под env-флагом
     `CYCLESRX_GFX8=1`, чтобы не ломать апстрим-поведение по умолчанию.
   - `device/hip/device_impl.cpp`: не уходить в ветку «binary kernel not found»;
     разрешить `compile_kernel()` (JIT) для gfx803.
   - `kernel/device/hip/CMakeLists.txt`: `gfx803` в `CYCLES_HIP_BINARIES_ARCH`
     (если идём через предкомпиляцию, а не JIT).
2. Собрать Cycles standalone: `WITH_CYCLES_DEVICE_HIP=ON`, `WITH_CYCLES_HIP_BINARIES=OFF`
   (JIT), `HIP_PATH` → наш тулчейн, `CYCLES_HIP_ADAPTIVE_COMPILE=1`.
3. Запустить headless-рендер простой сцены (`cycles --device HIP ...`), 64×64, 32 spp.
4. Записать результат и время в `bench/results.csv`.

**Критерий приёмки P2:** изображение получено, не отличается от CPU-рендера визуально,
процесс не падает, TDR не срабатывает, время зафиксировано.

---

## P3. Корректность и полнота фич

Матрица проверок (сцена на каждый пункт, сравнение с CPU):

- [ ] diffuse / glossy / glass / metallic
- [ ] тени, shadow catcher, holdout
- [ ] объёмы (volume scatter/absorption), subsurface
- [ ] motion blur, DOF
- [ ] adaptive sampling
- [ ] Light Tree / many lights
- [ ] passes (depth, normal, cryptomatte, denoising data)
- [ ] денойз OIDN (CPU) на выходе GPU-рендера
- [ ] большие сцены (память: 8 ГБ, текстуры, instancing)
- [ ] отмена рендера, повторный запуск, несколько кадров подряд

**Критерий приёмки P3:** нет визуальных артефактов, нет зависаний, разница с CPU в
пределах шума Монте-Карло на всех пунктах.

---

## P4. Производительность

1. Зафиксировать baseline: Blender 2.93 LTS + OpenCL на этой же карте (BMW27 / Classroom,
   640×360 и 1280×720, 64 spp).
2. Профилирование: тайминги по кернелам из `--debug-cycles`, эксперименты с:
   - `GPU_KERNEL_BLOCK_NUM_THREADS` / `GPU_KERNEL_MAX_REGISTERS` под wave64,
   - `-O2` vs `-O3`, `-ffast-math`, `-mllvm -amdgpu-*` флаги,
   - split vs мега-кернел,
   - размеры структур (`KernelGlobals`, `KernelData`) под регистровый лимит 255.
3. Вести таблицу «конфигурация → время» в `bench/results.csv`.

**Критерий приёмки P4:** ≥ 50 % скорости Blender 2.93 OpenCL на тех же сценах;
дальнейший рост — по результатам профилирования.

---

## P5. Продукт

- [ ] Сборка Blender 5.3 с нашим Cycles (а не только standalone) — UI, денойз, превью.
- [ ] Установщик/архив: Blender + наш `lib/kernel_gfx803.fatbin.zst` + инструкция.
- [ ] Скрипт `tools/bootstrap.ps1`: ставит тулчейн, собирает, гоняет смоук-тест.
- [ ] Документация для пользователя: «как включить GPU на RX 470/480/570/580/590».
- [ ] CI (GitHub Actions / локальный): сборка патча против нового тега Cycles.

---

## P6. Расширение (после P5)

- gfx900 (Vega 56/64) и gfx1010/gfx1012 (RX 5500/5600) — тем же механизмом, гейт по списку.
- Linux: тот же патч + ROCm-форк сообщества (rocm-gfx803 6.4.x) — там HIP-рантайм уже
  умеет Polaris.
- Vulkan-бекенд — отдельный исследовательский трек (`docs/04-strategy.md`, вариант C).

---

## Ближайшие три шага

1. Поставить HIP SDK 5.7.1 (или собрать LLVM 17 + device-libs) и прогнать тест
   «компилируется ли `kernel/device/hip/kernel.cpp` под gfx803».
2. Пока тулчейн ставится — собрать Cycles standalone в CPU-конфигурации, чтобы иметь
   рабочий бинарь и отлаженный build-пайплайн.
3. Написать патчи P2 и проверить первый рендер на 64×64.
