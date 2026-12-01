# Эксперимент: исполняет ли драйверный HIP gfx803 код-объекты

Это проверка гипотезы, от которой зависит весь проект.

## Что делаем

1. Компилируем тривиальное ядро `hello.hip` под **gfx803** сторонним clang (LLVM 17 —
   последняя версия, где gfx803 ещё есть).
2. Загружаем полученный код-объект через `amdhip64.dll` из драйвера AMD (HIP 5.7),
   без ROCm SDK.
3. Запускаем и проверяем результат.

## Воспроизведение

```bash
# 1. ядро -> код-объект gfx803
tools/toolchain/llvm17/bin/clang++.exe -x hip --offload-arch=gfx803 \
  --cuda-device-only -nogpuinc -nogpulib -O3 -c hello.hip -o hello.hsaco

# 2. host-загрузчик (собирается MSVC, см. build_probes.bat в ../probe)
cl /nologo /O2 host_hip_module.c /Fe:host_hip_module.exe

# 3. запуск
./host_hip_module.exe hello.hsaco
```

## Результат (2026-12-01, RX 580 2048SP, драйвер 31.0.21925.1001)

```
hipModuleLoadData -> hipSuccess (0)  <-- ключевой тест
hipModuleGetFunction("k") -> hipSuccess
hipModuleLaunchKernel -> hipSuccess (0)
hipDeviceSynchronize -> hipSuccess (0)
result = 42.000000 (ожидаем 42.0)
VERDICT: OK — драйвер исполняет gfx803 код-объект
```

## Ограничение эксперимента

Ядро не использует builtin-переменные (`threadIdx`, `blockIdx`) и математику из
device-libs. Следующий шаг — собрать под gfx803 полноценное ядро Cycles, для чего нужен
device-libc++ и device-libs (ocml/ockl). Это фаза P1 в `docs/05-roadmap.md`.
