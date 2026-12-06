# Patches for a standalone Cycles build

These are not needed for the Blender kit — the shim handles the device and
driver gates there. They exist for people building Cycles standalone from
source, and they document what was changed upstream.

Apply against Cycles `v5.3.0` (the Blender 5.3 branch):

```bat
git apply patches\cycles-gfx803\0001-hip-allow-gfx8.patch
```

| Patch | Effect |
|---|---|
| `0001-hip-allow-gfx8.patch` | `hipSupportsDevice()` accepts gfx801/802/803 when `CYCLESRX_GFX8=1` is set. The check is by architecture name, not compute capability, because HIP 5.7 does not implement all the attributes the latter would need. |
| `0002-cmake-hip-sdk-5-option.patch` | Adds `CYCLESRX_HIP_SDK_5`, which selects the HIP 5 `amdhip64.dll` / hipew5 layer instead of `amdhip64_6.dll`. |
| `0003-hip-skip-driver-version-check.patch` | Skips the "driver >= 6.2.41512" check in `CYCLESRX_GFX8` mode. The HIP 5.7 runtime is old by version number and perfectly capable here. |
| `0004-hip-launch-trace-and-sync-copies.patch` | Kernel launch tracing behind `CYCLESRX_TRACE_LAUNCH=1`, default-stream queues, synchronous copies and polling instead of a blocking wait. This is the compatibility mode that made standalone renders survive long enough to finish. |
| `0005-volume-albedo-unconditional.patch` | Fixes a real upstream bug: `VolumeIntegrateState::albedo` is declared under `#ifdef __DENOISING_FEATURES__` but used unconditionally, so builds without the denoiser fail to compile volume kernels. This one is not gfx803-specific. |

The patches are deliberately small and gated: building without the
`CYCLESRX_*` variables produces upstream behaviour. `0005` is the exception in
spirit — it should probably go upstream as is.

The standalone build itself needs the full Cycles dependency set
(`lib/windows_x64`, several GB) and is not covered here; `docs/building.md`
describes the toolchain the kernel build uses.
