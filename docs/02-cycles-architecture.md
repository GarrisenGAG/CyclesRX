# Анатомия Cycles 5.3: что именно придётся переписывать

Источник: `source/cycles-in-blender-5.3.0/` (из официального `blender-5.3.0.tar.xz`),
сверено с `source/cycles-standalone-5.3.0/` (тег `v5.3.0` репозитория `blender/cycles`).

## 1. Размер и состав

```
intern/cycles: 239 *.cpp  (104 770 строк)
               539 *.h    (113 650 строк)
                12 *.cu   (    390 строк)
итого ~220 тыс. строк C++ (без third_party)
```

Каталоги верхнего уровня:

| Каталог | Что внутри |
|---|---|
| `device/` | абстракция устройства, бекенды (cpu, cuda, hip, hiprt, metal, oneapi, optix, dummy, multi) |
| `kernel/` | код ядер: BVH-обход, затенение, интегратор; `kernel/device/<backend>` — точка входа ядра для бекенда |
| `integrator/` | логика прохода пути на CPU-стороне (генерация задач, `WorkTile`), общая для всех устройств |
| `bvh/` | BVH2 / Embree / OptiX / Metal BVH |
| `graph/` | граф шейдеров, нодовая система |
| `scene/` | сцена, геометрия, текстуры, камеры |
| `session/` | сессия рендера, буферы, денойзинг |
| `util/` | математика, типы (`types_float3.h` и т.п.), потоки, MD5, пути |
| `app/` | standalone-приложение Cycles (CLI/API) |
| `blender/` | мост в Blender (в standalone-репозитории его нет) |
| `hydra/` | USD Hydra delegate |

## 2. Абстракция устройства

`device/device.h` — базовый класс `Device` с **52 виртуальными методами**. Бекенд обязан
реализовать, по сути, четыре группы:

1. **Память**: `mem_alloc`, `mem_alloc_sub_ptr`, `mem_free`, `mem_copy_to`, `mem_copy_from`,
   `mem_zero`, `mem_device_ptr`, `get_device_memory_info`, `init_host_memory`.
2. **Ядра**: `load_kernels(features)` — загрузка/компиляция всех ядер; `release_kernels`.
3. **Очередь исполнения**: `gpu_queue_create()` → `DeviceQueue` (`device/queue.h`) с
   `enqueue(DeviceKernel, work_size, args)`; ядро выбирается по элементу `DeviceKernel`.
4. **Опционально**: `build_bvh`, `tex_alloc` (текстуры), `graphics_interop` (показ в вьюпорте),
   `denoise` (OIDN по умолчанию считается на CPU, GPU-денойз — отдельная история).

Фабрика `Device::create()` (`device/device.cpp`) — `switch` по `DeviceType`; добавление
нового бекенда = новый `case` + подкаталог в `device/` и `kernel/device/`.

## 3. Ядра: их 50+

`kernel/types.h`, enum `DeviceKernel` — около 55 значений, сгруппированы так:

- **Интегратор**: `INTEGRATOR_INIT_FROM_CAMERA`, `INTERSECT_CLOSEST`, `INTERSECT_SHADOW`,
  `INTERSECT_SUBSURFACE`, `INTERSECT_VOLUME_STACK`, `INTERSECT_DEDICATED_LIGHT`,
  `INTERSECT_MNEE`, `SHADE_BACKGROUND`, `SHADE_SURFACE`, `SHADE_VOLUME`,
  `SHADE_SHADOW`, `SHADOW_PATH_MNEE_PENDING`, **`MEGAKERNEL`** …
- **Управление путями (split-схема)**: `QUEUED_PATHS_ARRAY`, `ACTIVE_PATHS_ARRAY`,
  `TERMINATED_PATHS_ARRAY`, `SORTED_PATHS_ARRAY`, `SORT_BUCKET_PASS`, `SORT_WRITE_PASS`,
  `COMPACT_PATHS_ARRAY`, `COMPACT_STATES`, `RESET`, `SHADOW_CATCHER_COUNT_POSSIBLE_SPLITS`.
- **Шейдеры/утилиты**: `SHADER_EVAL_DISPLACE`, `SHADER_EVAL_BACKGROUND`,
  `SHADER_EVAL_CURVE_SHADOW_TRANSPARENCY`, `SHADER_EVAL_VOLUME_DENSITY`.
- **Фильмы/пост**: `FILM_CONVERT_*` (много вариантов под разные форматы пикселей),
  `ADAPTIVE_SAMPLING_*`, `FILTER_*`, `CRYPTOMATTE_POSTPROCESS`, `PREFIX_SUM`.

Важно: **современные GPU-бекенды Cycles уже работают по split-схеме** (отдельные ядра
`INTERSECT_*`, `SHADE_*`, сортировка/компакция путей), плюс опциональный мега-кернел.
То есть архитектурно это ровно та же идея, что в OpenCL split kernel из 2.93 — просто
реализованная на C++/HIP/CUDA/Metal вместо OpenCL C.

## 4. Как устроен HIP-бекенд (наш ближайший образец)

```
device/hip/            ~2 275 строк
  device_impl.cpp/.h   — реализация Device: память, текстуры, загрузка ядер
  queue.cpp/.h         — hipStream, hipModuleLaunchKernel, конфигурация блоков
  kernel.cpp/.h        — hipModuleGetFunction по имени "kernel_gpu_<name>"
  util.cpp/.h          — гейты поддержки, имя архитектуры (gcnArchName)
  graphics_interop.cpp — показ в вьюпорте через GL/D3D интероп
kernel/device/hip/
  kernel.cpp           — точка входа: включает kernel/device/gpu/* и все ядра
  compat.h             — макросы ccl_device, типы, семантика GPU
  config.h             — ccl_gpu_kernel(block, regs) → __launch_bounds__ и размеры блоков
  globals.h            — KernelGlobals
```

Сборка ядер (`kernel/device/hip/CMakeLists.txt`):

```
hipcc --offload-arch=<arch> --genco kernel.cpp ... -o kernel_<arch>.fatbin
zstd -19 → kernel_<arch>.fatbin.zst → install/lib/
```

Список архитектур — переменная CMake `CYCLES_HIP_BINARIES_ARCH`. В поставку попадают
только те, что прописаны при сборке.

Загрузка (`device/hip/device_impl.cpp`, `compile_kernel`):

1. если есть предкомпилированный `lib/kernel_<arch>.fatbin.zst` — берём его;
2. иначе **JIT**: ищет `hipcc` (`hipewCompilerPath`), собирает ядро в кэш
   `.../kernels/cycles_kernel_<arch>_<md5>` и грузит `hipModuleLoadData`.
   JIT включается переменной окружения **`CYCLES_HIP_ADAPTIVE_COMPILE=1`**
   (`util/debug.cpp:65`), иначе на Windows при наличии предкомпилированных ядер
   путь закрыт.

Гейт поддержки (`device/hip/util.h`):

```cpp
static inline bool hipSupportsDevice(const int hipDevId)
{
  int major, minor;
  hipDeviceGetAttribute(&major, hipDeviceAttributeComputeCapabilityMajor, hipDevId);
  hipDeviceGetAttribute(&minor, hipDeviceAttributeComputeCapabilityMinor, hipDevId);
  return (major >= 10);   /* RDNA1 и новее; gfx803 = 8.0 → отказ */
}
```

Плюс `hipSupportsDeviceOIDN()` — белый список gfx1030/gfx11xx/gfx12xx для GPU-денойза
(нам не нужен, OIDN может считать на CPU).

## 5. Что это значит для порта

Минимальный диф для «оживления» HIP-бекенда на gfx803:

| Место | Изменение |
|---|---|
| `device/hip/util.h` | `hipSupportsDevice`: разрешить `major == 8 && minor == 0` (или env-override) |
| `device/hip/device_impl.cpp` | не уходить в ветку «binary kernel not found», разрешить JIT для gfx803 |
| `kernel/device/hip/CMakeLists.txt` | добавить `gfx803` в `CYCLES_HIP_BINARIES_ARCH` |
| сборка | свой `hipcc`/clang на LLVM ≤ 17 + device-libs, собранные под gfx803 |

Ядерный код (220 тыс. строк) при этом **не трогаем вообще** — это главный аргумент
в пользу HIP-пути против OpenCL-пути.

Ограничения, которые надо принять:

- `WITH_HIPRT=OFF` — аппаратного RT на Polaris нет, циклы идут по BVH2.
- `WITH_CYCLES_DEVICE_ONEAPI`, `OPTIX`, `METAL` — выключены.
- GPU-денойз (OIDN на HIP) не работает; денойз на CPU — штатный режим Cycles, ничего
  страшного.
- Вьюпортный interop (GL/D3D) — вторичная задача; сначала headless-рендер.
