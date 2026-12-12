# Cycles patches for gfx803

`.patch` files that are applied to `intern/cycles` (or to
`source/cycles-standalone-5.3.0/`) to bring the HIP backend to life on Polaris live here.

Expected set (see `docs/05-roadmap.md`, phase P2):

| File | What it changes |
|---|---|
| `0001-hip-allow-gfx8.patch` | `device/hip/util.h`: `hipSupportsDevice()` allows 8.0 under `CYCLESRX_GFX8=1` |
| `0002-hip-jit-gfx803.patch` | `device/hip/device_impl.cpp`: do not bail out with "binary kernel not found", allow JIT for gfx803 |
| `0003-hip-gfx803-arch.patch` | `kernel/device/hip/CMakeLists.txt`: gfx803 in `CYCLES_HIP_BINARIES_ARCH` |

Rules:

- Patches must not change the default behaviour for supported cards.
- Every deviation from upstream sits behind an env flag (`CYCLESRX_*`), so a "clean"
  Cycles can be built from the same tree.
- Every patch must apply to tag `v5.3.0` and, where possible, to current `main`.
- After the edits run `git diff > patches/cycles-gfx803/NNNN-name.patch` from the
  upstream clone.
