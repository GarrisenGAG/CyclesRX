# tools/cyclesrx - Cycles on gfx803 inside a stock Blender

A kit that makes Cycles in an **installed** Blender render on old Radeon cards
(Polaris: RX 470/480/570/580/590, gfx803). `blender.exe` is not modified: a shim
`amdhip64_6.dll` and a precompiled kernel `kernel_gfx803.fatbin.zst` are added.

Details and test results: `docs/09-blender-integration.md`.

## File map

| File | Purpose |
|---|---|
| `Install-CyclesRX.cmd` / `cyclesrx.ps1` | installer: finds Blender, installs 2 files, runs a test render, supports `-Revert` |
| `selftest.py` | self-test: HIP device, render, denoise, compositor, PNG |
| `verify_features.py` | combined scene with 12 features plus comparison against a CPU reference |
| `viewport_check.py` | GUI viewport check (Rendered + screenshot + exit) |
| `Render-Retry.cmd` / `render_retry.ps1` | background .blend render with retries (forces Cycles + GPU, works around a driver race) |
| `force_gpu.py` | switches the scene to Cycles + HIP device (used by `Render-Retry.cmd`) |
| `test_stability.sh` | driver crash statistics: N runs in a row (`--json` prints a machine-readable summary) |
| `soak_gui.py` | long GUI session: periodic renders plus process memory, 8 h (needs a working WGL) |
| `soak_headless.py` | the same without GUI: one Blender process, render every N minutes, CSV + memory drift + `skipped` |
| `soak_leak.ps1` | long render plus measurement of memory growth and of the missed `release()` counter |
| `diag/collect_gpu_hang.ps1` | hang/TDR diagnostics: event logs, driver, TDR registry, dumps, logs, `.blend` into a zip |
| `verify_features_gpu.sh` | runs the combined scene on the GPU with retries |
| `build_kernel.py` | builds the gfx803 kernel from `...\cycles\source` of the installed Blender. Applies the kernel patches itself (`--patches auto`: 0005, 0006, 0007 onto a copy of the sources) and writes `<out>.meta.json`: version, sha256 of `blender.exe`, `source_patches`. `--meta-only` updates the metadata without a rebuild |
| `patch_blender_interop.py` | removes the upstream gate in a stock `blender.exe`: `HIPDevice::should_use_graphics_interop` for OPENGL -> true (signature + `--revert`/`--check`); Vulkan/Metal stay false |
| `../setup/` | graphical installer `CyclesRX-Setup.exe`: one exe with the kernel and the shim inside, Blender autodetection, installation with backups, optional interop patch, uninstall. Silent mode `/selftest`, `/install`, `/uninstall` |
| `interop_probe.py` | HIP-GL interop check: hidden window + WGL, PBO/texture registration, map/unmap, data parity, cost of a copy versus interop (12.12: works, 300/300 cycles) |
| `ci/kernel_job.py` | kernel CI job: metadata -> build -> install into Blender -> `verify_features` -> `package.py` -> `manifest.json` (`--force`, `--skip-build`, `--check`) |
| `package.py` | builds `dist\CyclesRX` (installer plus artifacts) |
| `hip_shim/` | shim sources: `gen_shim.py`, `shim.c`, `props5_tu.c`, `props6_tu.c`, `build_shim.bat` |

## Quick development cycle

```bash
# 1. Regenerate the tables from the hipew headers and build the shim
python tools/cyclesrx/hip_shim/gen_shim.py
cmd //c tools/cyclesrx/hip_shim/build_shim.bat      # requires MSVC (vcvars64.bat)

# 2. Rebuild the kernel for gfx803 from the sources of the installed Blender (~5 min)
python tools/cyclesrx/build_kernel.py --blender "C:/Program Files (x86)/Steam/steamapps/common/Blender" \
       --out build/tmp/kernel_gfx803.fatbin.zst

# 3. Test against the installed Blender
bash tools/cyclesrx/test_stability.sh 8
bash tools/cyclesrx/verify_features_gpu.sh 6

# 4. Build the distribution
python tools/cyclesrx/package.py --kernel build/tmp/kernel_gfx803.fatbin.zst
```

Kernel check in isolation (without Blender): `tools/exp-gfx803/host_hip_module.exe`
or a ctypes probe that loads `amdhip64_6.dll` and calls
`hipGetDevicePropertiesR0600` / `hipModuleLoadData`.

## Shim environment variables

| Variable | Default | Effect |
|---|---|---|
| `CYCLESRX_HIP_COMPAT` | 1 | synchronous copies, `hipStreamDefault`, polling instead of `hipStreamSynchronize` |
| `CYCLESRX_HIP_LOG` | 1 | log to `%TEMP%\cyclesrx-hip.log`; 0 is silent, 2 logs every kernel launch |
| `CYCLESRX_HIP_SERIALIZE` | 0 | mutex around kernel launches |
| `CYCLESRX_HIP_SINGLE_STREAM` | 0 | all queues on one stream |
| `CYCLESRX_HIP_NO_HOSTMAP` | 0 | do not report `canMapHostMemory` |
| `CYCLESRX_HIP_CC_SPOOF` | 1 | report compute capability 10.0 for gfx80x |
| `CYCLESRX_HIP_WARMUP` | 0 | warm up the runtime (malloc/memset/sync) in `hipInit` |
| `CYCLESRX_HIP_NO_LMEM_RESIZE` | 0 | drop the `hipDeviceLmemResizeToMax` flag from the context |
| `CYCLESRX_HIP_LAUNCH_API` | normal | `ext` -> `hipExtModuleLaunchKernel`, `hcc` -> `hipHccModuleLaunchKernel` (bypasses the buggy branch, see docs/10) |
| `CYCLESRX_HIP_SYNC_LAUNCH` | 0 | synchronize after every kernel launch (diagnoses the lifetime of the arguments) |
| `CYCLESRX_HIP_WARM_KERNELS` | 0 | touch the metadata of every function (`hipFuncGetAttribute` + occupancy) right after `hipModuleGetFunction` |
| `CYCLESRX_HIP_WARM_PREFIX` | 0 | "warm" `kernel_gpu_prefix_sum` as soon as the function is obtained (launch with `n=0`, safe because the kernel body sits under `if (num_values >= local_size)`); a test of hypothesis H6 |
| `CYCLESRX_HIP_HOOK_RELEASE` | 1 | replace `release()` in the driver memory so that `release()` is skipped for a known garbage pointer; this is the crash workaround (see docs/11 §13.8); `0` turns it off. The function is located **by fingerprint** (48 bytes in `.text`), not by a fixed offset: on the verified build it is found at `+0x3A8D60`, on another build the hook is not installed and `%TEMP%\cyclesrx-hook.status` records `installed=0 match=missing\|ambiguous` |
| `CYCLESRX_HIP_VEH` | 0 | vectored exception handler: on an AV inside the driver it writes registers and a stack unwound through `.pdata` to `%TEMP%\cyclesrx-veh.log` |
| `CYCLESRX_HIP_EMU_PREFIX` | - | **removed from the distribution**: CPU emulation of `kernel_gpu_prefix_sum` does not stop the crashes (24 runs: 9 successes / 15 crashes) and is compiled only with `-DCYCLESRX_ENABLE_EMU` for diagnostics |
| `CYCLESRX_HIP_RUNTIME` | - | path to a different `amdhip64.dll` (test another runtime without touching the system) |
| `CYCLESRX_HIP_LEAK_FIX` | 0 | path B against the leak: find the object being freed by the vtable of its neighbour (tested, ambiguous, kept for diagnostics) |
| `CYCLESRX_HIP_HOOK_DIAG` | 0 | diagnostics of a missed `release()`: stack with module offsets, caller registers, child array of the object (first 40 misses). This is what localized the leak: `docs/12 §0.2` |
| `CYCLESRX_HIP_GL_INTEROP` | - | in a **rebuilt Blender** with patch `0008`: allows GL interop for the viewport instead of copying the frame (verified with `interop_probe.py`: 4.4 ms -> 0.03 ms per 1080p frame). The default is the upstream behaviour, copying |
| `CYCLESRX_OCIO_CONFIG` | - | (standalone) path to `config.ocio`, for example `<Blender>/<ver>/datafiles/colormanagement/config.ocio`: enables the display view transform for PNG/JPEG (patch `0009`) |
| `CYCLESRX_OCIO` | 1 | `0` forces gamma 1/2.2 instead of OCIO (comparison of the two paths) |
| `CYCLESRX_OCIO_VIEW` / `CYCLESRX_OCIO_DISPLAY` | - | override view/display (the defaults come from the config) |

Hook status: `%TEMP%\cyclesrx-hook.status` holds one line
`installed=... offset=... match=... skipped=...`; it is read by the installer
(warning) and by the leak soak (`soak_leak.ps1`).

> ⚠️ Do not put foreign `amdhip64_*.dll` on `PATH`: Blender 5.3 walks the names
> `amdhip64_6.dll` -> `amdhip64_7.dll` and, having found for example a HIP 7.2
> runtime, loads it instead of the shim and crashes in its `DllMain`.

Process settings go through the environment only: the shim reads no files.

## Pitfalls (verified in practice)

- **The standalone build is a HIP6 client** (`-DCYCLESRX_HIP_SDK_5=OFF`, done by
  `work/build-hip.bat`) and loads `amdhip64_6.dll`, the same shim as Blender.
  The shim finds the system `amdhip64.dll` by absolute path itself, so there is
  no need to place it under the name `amdhip64.dll` (that would recurse).

- **The kernel must be built from the `source/` of the Blender it is installed into.**
  A different minor version means a different `KernelGlobals` ABI; the kernel either
  fails to load or produces garbage.
- **Do not build the kernel without `-amdgpu-early-inline-all`**: the driver loads
  the module but produces a black frame (the `tools/toolchain/hipcc` wrapper adds the flag).
- **`hipMemoryType` and `HIP_MEMCPY3D` differ between HIP 5 and HIP 6**: without the
  translation in the shim, image textures fail (`Invalid value in hipDrvMemcpy2DUnaligned`).
- **Save `.ps1` for PowerShell 5.1 with a BOM (UTF-8)**, otherwise Cyrillic breaks the
  parser; keep `.cmd` ASCII-only.
- **The toolchain linker does not accept forwarders in `.def`**: forwarders are
  generated in C (`gen/shim_forward.c`).
- **Without the shim the gfx803 driver crashes on about 50% of runs.** This is not a
  regression: the shim works around it with the `release()` hook (fingerprint search,
  status in `%TEMP%\cyclesrx-hook.status`). With the hook a series of 300/300 passes
  without crashes. On a foreign driver build the hook is not installed, and then
  `Render-Retry.cmd` is the fallback.
