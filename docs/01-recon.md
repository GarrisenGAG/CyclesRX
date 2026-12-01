# Разведка: что реально есть на этой машине

Дата снятия данных: 1 декабря 2026. Все числа ниже — вывод собственных пробников из
`tools/probe/`, а не пересказ документации.

## 1. Железо и драйвер

| Параметр | Значение |
|---|---|
| GPU | **AMD Radeon RX 580 2048SP** (Polaris 20, `Ellesmere`, gfx803) |
| VRAM | 8192 MiB (max single alloc 6745 MiB) |
| CU / частота | 32 CU / 1284 MHz (в устройствах OpenCL) |
| Драйвер | 31.0.21925.1001 (дата 2026-05-20) |
| ОС | Windows 11 Pro build 26200 |

Комментарий: «2048SP» — это китайская OEM-версия RX 580 на 32 CU (по сути RX 570).
Для нас важно одно: **gfx803**, то есть последнее поколение GCN, которое AMD выпилила из
ROCm ещё в 4.5.

## 2. OpenCL-стек (драйверный)

`clGetPlatformIDs` через `amdocl64.dll` из DriverStore:

```
platform name     : AMD Accelerated Parallel Processing
platform version  : OpenCL 2.1 AMD-APP (3584.0)
device name       : Ellesmere
device version    : OpenCL 2.0 AMD-APP (3584.0)
driver version    : 3584.0 (PAL,HSAIL)
opencl c          : OpenCL C 2.0
compute units     : 32
clock             : 1284 MHz
global mem        : 8192 MiB
local mem         : 32 KiB (on-chip)
max work-group    : 256
fp64              : есть, FMA
SVM               : coarse + fine-buffer
on-device queues  : да
IL (SPIR-V)       : нет
cl_khr_subgroups  : да
cl_khr_fp16       : да
cl_khr_mipmap_image, cl_khr_3d_image_writes, cl_khr_depth_images : да
cl_amd_media_ops, cl_amd_vec3, cl_amd_printf, cl_amd_device_attribute_query : да
```

**Ключевые выводы:**

1. Компилятор ядер живой и работает по gfx803 прямо сейчас:
   ```
   build ok in 51 ms
   0.512 ms/kernel  ->  1048.7 GFLOP/s (fp32, fma)
   ```
   То есть 32 CU Polaris выдают ~1 TFLOP/s fp32 на простом FMA-цикле — порядок величины,
   ожидаемый для RX 580 (пиковая ~6.2 TFLOP/s, мы меряли заведомо неоптимальное ядро).
2. `cl_khr_subgroups` и `cl_khr_fp16` есть — это ровно те расширения, которых не хватало
   OpenCL-бекенду Cycles в 2012–2016. Значит порог входа для OpenCL-пути ниже, чем тогда.
3. **SPIR-V нет.** Значит ядра придётся компилировать из OpenCL C силами драйверного
   компилятора (медленно, секунды-минуты на большой кернел), кэшировать бинарники и
   раздавать их в поставке.
4. **ICD-регистрация отсутствует**: ключа `HKLM\SOFTWARE\Khronos\OpenCL\Vendors` в реестре
   нет, `amdocl64.dll` лежит только в `DriverStore` и в `System32` не скопирован. Поэтому
   *обычные* приложения (включая Blender 2.93) GPU через OpenCL не увидят, пока ICD не
   зарегистрирован. Мы грузим DLL напрямую по пути из DriverStore.
   Для работы в штатном режиме нужно либо переустановить драйвер с компонентом OpenCL,
   либо добавить ключ реестра (нужны права администратора) — см. `docs/06-build-windows.md`.

## 3. HIP-стек (драйверный)

В `C:\Windows\System32\amdhip64.dll` лежит полноценный HIP-рантайм:

```
FileVersion : 10.0.3584.0
ProductName : amdhip64 5.7 AMD-APP.dbg (3584.0)
hipRuntimeGetVersion -> 50731541   (5.7.31541)
hipGetDeviceCount    -> hipSuccess (1)
device 0 name        -> AMD Radeon RX 580 2048SP
total mem            -> 8.00 GiB
hipGetDeviceProperties -> hipSuccess
```

**Ключевой вывод:** драйверный HIP 5.7 **видит** RX 580 и отдаёт её как обычное устройство.
Официально «HIP на Windows не поддерживает Polaris», но фактически агент создаётся.
Остаётся открытым вопрос, примет ли рантайм *код-объект*, собранный под gfx803 — это
решающий эксперимент `tools/exp-gfx803/` (см. `docs/04-strategy.md`).

HIP SDK (полный, с `hipcc`, `clang`, `rocm-device-libs`) на машине **не установлен**:
каталога `C:\Program Files\AMD\ROCm` нет, `hipcc`/`rocminfo` не найдены. То есть
`amdhip64.dll` приехал вместе с драйвером, а не с SDK.

## 4. Инструменты сборки

| Компонент | Статус |
|---|---|
| MSVC 14.52.37025 (VS в `D:\VisualStudio`) | есть |
| Windows SDK 10.0.26100.0 | есть |
| CMake 4.5.1 | скачан в `tools/toolchain/cmake-4.5.1-windows-x86_64` |
| Ninja 1.13.2 | скачан в `tools/toolchain/ninja` |
| git 2.56.1 + git-lfs 3.8.1 | есть |
| Python 3.14.9 | есть (без pip) |
| LLVM/Clang 17.0.6 (для gfx803) | скачан установщиком в `tools/toolchain/` |
| clang, cmake, ninja в PATH | нет — используем локальные копии из `tools/toolchain` |

## 5. Что это означает для проекта

- Железо живое и считает: ~1 TFLOP/s fp32 на наивном FMA-ядре (заведомо не оптимум;
  реальный потолок RX 580 по паспорту ~6 TFLOP/s). Реальную скорость Cycles мы узнаем
  только после запуска бекенда — цифра нужна как точка отсчёта, а не как прогноз.
- Оба потенциальных рантайма (OpenCL 2.0 и HIP 5.7) на машине присутствуют и видят карту.
- Апстрим-путь закрыт на уровне софта, а не железа: гейт `compute capability >= 10` в
  `device/hip/util.h`, отсутствие fatbin для gfx803 и отсутствие OpenCL-бекенда в Cycles 5.3.
