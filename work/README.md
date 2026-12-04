# Рабочая среда CyclesRX

Здесь живёт всё, что нужно для сборки и тестов.

```
work/
├── env.bat           окружение: MSVC + cmake/ninja + HIP SDK + наши флаги
├── build-cpu.bat     сборка Cycles standalone (CPU) → build/cpu/bin/cycles.exe
├── build-hip.bat     сборка Cycles с HIP-бекендом   → build/hip/bin/cycles.exe
├── test-hip.bat      смоук-рендер на GPU (один процесс)
├── render-retry.bat  рендер с повторами — обход падений драйвера gfx803
└── cycles/           git-клон blender/cycles, тег v5.3.0 (+ lib/windows_x64)
```

## Порядок работы

```bat
rem 1. Собрать (один раз, ~20-30 минут)
work\build-hip.bat

rem 2. Отрендерить (с повторами; драйвер gfx803 падает ~в половине запусков)
work\render-retry.bat work\cycles\examples\scene_cube_sky_hosek_wilkie.xml 32 800 500 build\tmp\sky.png

rem 3. Для отладки — один запуск без повторов
work\test-hip.bat work\cycles\examples\scene_monkey_flat.xml 4
```

Из git-bash то же самое:

```bash
MSYS2_ARG_CONV_EXCL='*' cmd.exe /c "C:\Users\gxcea\Projects\Clang\CyclesRx\work\build-hip.bat"
```

## Патчи

Дерево `work/cycles` — обычный git. Правки:

```bash
cd work/cycles
# ...правим src/...
git diff -- src/ > ../../patches/cycles-gfx803/NNNN-имя.patch
```

Текущий набор патчей — `../patches/cycles-gfx803/`.

## Что где искать при проблемах

| Симптом | Куда смотреть |
|---|---|
| `HIP backend requires AMD RDNA graphics card or up` | не выставлен `CYCLESRX_GFX8=1` (env.bat) |
| `HIP hipcc compiler not found` | не выставлен `HIP_ROCCLR_HOME` (env.bat) |
| `error STL1000: expected Clang 22 or newer` | обёртка hipcc не подложила STL от VS 17.8 |
| `unknown architecture gfx803` | взят не тот clang (нужен 17.x из HIP SDK 5.7.1) |
| Ядро компилируется 3-4 минуты | нормально: JIT-сборка всего ядра Cycles под gfx803 |
| Процесс падает с 0xC0000005 в `amdhip64.dll` | гонка драйвера HIP 5.7 (~50 % запусков). Запускать через `work\render-retry.bat`; менять API бесполезно |
| PNG чёрный, без ошибок | ядро собрано без `-amdgpu-early-inline-all`; вернуть оригинальные флаги обёртки hipcc и пересобрать кэш |
