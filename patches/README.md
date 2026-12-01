# Патчи Cycles под gfx803

Сюда складываются `.patch`-файлы, которые применяются к `intern/cycles` (или к
`source/cycles-standalone-5.3.0/`) и оживляют HIP-бекенд на Polaris.

Ожидаемый набор (см. `docs/05-roadmap.md`, фаза P2):

| Файл | Что меняет |
|---|---|
| `0001-hip-allow-gfx8.patch` | `device/hip/util.h`: `hipSupportsDevice()` разрешает 8.0 под `CYCLESRX_GFX8=1` |
| `0002-hip-jit-gfx803.patch` | `device/hip/device_impl.cpp`: не уходить в «binary kernel not found», разрешить JIT для gfx803 |
| `0003-hip-gfx803-arch.patch` | `kernel/device/hip/CMakeLists.txt`: gfx803 в `CYCLES_HIP_BINARIES_ARCH` |

Правила:

- Патчи не должны менять поведение по умолчанию для поддерживаемых карт.
- Все отклонения от апстрима — под env-флагом (`CYCLESRX_*`), чтобы можно было собрать
  «чистый» Cycles из того же дерева.
- Каждый патч должен применяться к тегу `v5.3.0` и, по возможности, к текущему `main`.
- После правок — `git diff > patches/cycles-gfx803/NNNN-name.patch` из клона апстрима.
