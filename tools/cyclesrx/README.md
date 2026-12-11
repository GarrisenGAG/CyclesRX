# tools/cyclesrx

The installer, the shim sources, and the scripts used to verify a card.

## Files

| File | Purpose |
|---|---|
| `Install-CyclesRX.cmd`, `cyclesrx.ps1` | the installer: finds Blender, copies the shim and kernel, test-renders, rolls back with `-Revert` |
| `selftest.py` | GPU self-test inside Blender: HIP device, render, denoise, compositor, PNG |
| `verify_features.py` | one scene with twelve Cycles features plus a CPU comparison |
| `viewport_check.py` | switches the viewport to Rendered in a GUI session and screenshots it |
| `Render-Retry.cmd`, `render_retry.ps1` | background render with process restarts (the driver race) |
| `force_gpu.py` | puts a .blend on Cycles + HIP before rendering (used by the retry wrapper) |
| `test_stability.sh` | runs the self-test N times and counts driver crashes |
| `diag_crash_sites.sh` | extracts RIP offsets and fault addresses from the crash logs |
| `verify_features_gpu.sh` | feature scene on the GPU with retries |
| `build_kernel.py` | builds `kernel_gfx803.fatbin.zst` from the sources inside Blender; writes `<out>.meta.json` (Blender version plus the SHA-256 of `blender.exe`), `--meta-only` refreshes the metadata without a rebuild |
| `package.py` | assembles `dist/CyclesRX` |
| `soak_headless.py` | long background soak: renders on a timer and samples private bytes plus the skipped `release()` count |
| `soak_gui.py` | the same in a GUI session (needs working WGL) |
| `soak_leak.ps1` | long render with memory sampling only |
| `diag/collect_gpu_hang.ps1` | collects event logs, TDR settings, live kernel dumps and the running `.blend` when the GPU hangs |
| `hip_shim/` | shim sources: `shim.c`, `props5_tu.c`, `props6_tu.c`, `gen_shim.py`, generated tables in `gen/`, `build_shim.bat` |

The minimal probes used to isolate rendering defects live in
[`bench/`](../../bench/README.md).

Build instructions are in [../../docs/building.md](../../docs/building.md).

## Self-test and feature scene

Both run inside Blender and print machine-readable lines:

```bat
blender.exe -b --factory-startup --python tools\cyclesrx\selftest.py
blender.exe -b --factory-startup --python tools\cyclesrx\verify_features.py
blender.exe -b --factory-startup --python tools\cyclesrx\verify_features.py -- --cpu
```

Useful variables: `CYCLESRX_SELFTEST_OUT`, `CYCLESRX_SELFTEST_SAMPLES`,
`CYCLESRX_FEAT_OUT`, `CYCLESRX_FEAT_SAMPLES`, `CYCLESRX_FEAT_X`,
`CYCLESRX_FEAT_Y`, `CYCLESRX_FEAT_COMPARE` (path to a reference PNG).

The feature comparison uses numpy, which ships with Blender's Python.

`light_linking` compares a GPU render against a CPU one, so it currently fails
on the GPU for the same reason the shadow check does: the shadow-ray traversal
returns false hits, and a light-linked cube can come out completely dark
([the shadows](../../docs/how-it-works.md#the-shadows)). A `light_linking: FAIL`
on the GPU is expected until that is fixed; the other checks and `--cpu` are
unaffected.

## Shim environment variables

The shim reads configuration from the environment only; it never reads files.
Defaults are what the installer ships.

| Variable | Default | Effect |
|---|---|---|
| `CYCLESRX_HIP_COMPAT` | 1 | synchronous copies, default stream, polling instead of `hipStreamSynchronize` |
| `CYCLESRX_HIP_LOG` | 1 | log to `%TEMP%\cyclesrx-hip.log`; 0 silent, 2 log every kernel launch |
| `CYCLESRX_HIP_SERIALIZE` | 0 | mutex around kernel launches |
| `CYCLESRX_HIP_SINGLE_STREAM` | 0 | put all queues on one stream |
| `CYCLESRX_HIP_NO_HOSTMAP` | 0 | report `canMapHostMemory = 0` |
| `CYCLESRX_HIP_CC_SPOOF` | 1 | report compute capability 10.0 for gfx80x |
| `CYCLESRX_HIP_WARMUP` | 0 | warm the runtime (malloc/memset/sync) during `hipInit` |
| `CYCLESRX_HIP_NO_LMEM_RESIZE` | 0 | drop `hipDeviceLmemResizeToMax` from context creation |
| `CYCLESRX_HIP_LAUNCH_API` | normal | `ext` uses `hipExtModuleLaunchKernel`, `hcc` uses `hipHccModuleLaunchKernel` |
| `CYCLESRX_HIP_SYNC_LAUNCH` | 0 | synchronize after every kernel launch |
| `CYCLESRX_HIP_WARM_KERNELS` | 0 | touch each function's metadata (`hipFuncGetAttribute`, occupancy) after `hipModuleGetFunction` |
| `CYCLESRX_HIP_WARM_PREFIX` | 0 | launch `kernel_gpu_prefix_sum` with `n=0` right after fetching it |
| `CYCLESRX_HIP_EMU_PREFIX` | 0 | compute `kernel_gpu_prefix_sum` on the CPU instead of the GPU (exact prefix sum; moves the crash rather than fixing it, see the crash notes) |
| `CYCLESRX_HIP_HOOK_RELEASE` | 1 | patch the driver's `release()` in memory and skip calls with a garbage pointer (see [the fix](../../docs/how-it-works.md#the-fix)) |
| `CYCLESRX_HIP_VEH` | 0 | install a vectored exception handler that logs and resumes where the driver faults |
| `CYCLESRX_HIP_RUNTIME` | — | path to a different `amdhip64.dll` |

The hook writes `%TEMP%\cyclesrx-hook.status`:
`installed=1 offset=0x3A8D60 match=scan skipped=N`, or `installed=0 match=missing`
when the fingerprint of the function is not found in the loaded driver.

None of the switches fixed the crash; they are kept because they were used to
rule things out and are useful when testing a different runtime. See
[../../docs/how-it-works.md](../../docs/how-it-works.md#the-crash).

## Logs

| File | Content |
|---|---|
| `%TEMP%\cyclesrx-hip.log` | shim log (module base, device, launches) |
| `%TEMP%\cyclesrx_verify.log` | test render from the installer |
| `%TEMP%\cyclesrx_render.log` | last background render attempt |

`CYCLESRX_HIP_LOG=2` plus `diag_crash_sites.sh` is how the fixed crash offset
was established: the shim log has the module base, `blender.crash.txt` has the
exception address.
