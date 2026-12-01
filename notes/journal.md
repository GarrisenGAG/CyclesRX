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
