# CyclesRX build environment

Everything needed for building and testing lives here.

```
work/
├── env.bat           environment: MSVC + cmake/ninja + HIP SDK + our flags
├── build-cpu.bat     build Cycles standalone (CPU) -> build/cpu/bin/cycles.exe
├── build-hip.bat     build Cycles with the HIP backend -> build/hip/bin/cycles.exe
├── test-hip.bat      smoke render on the GPU (single process)
├── render-retry.bat  render with retries, works around the gfx803 driver crashes
└── cycles/           git clone of blender/cycles, tag v5.3.0 (+ lib/windows_x64)
```

## Workflow

```bat
rem 1. Build (once, ~20-30 minutes)
work\build-hip.bat

rem 2. Render (with retries; the gfx803 driver crashes on about half of the runs)
work\render-retry.bat work\cycles\examples\scene_cube_sky_hosek_wilkie.xml 32 800 500 build\tmp\sky.png

rem 3. For debugging, a single run without retries
work\test-hip.bat work\cycles\examples\scene_monkey_flat.xml 4
```

From git-bash the same looks like this:

```bash
MSYS2_ARG_CONV_EXCL='*' cmd.exe /c "C:\Users\gxcea\Projects\Clang\CyclesRx\work\build-hip.bat"
```

## Patches

The `work/cycles` tree is plain git. Edits:

```bash
cd work/cycles
# ...edit src/...
git diff -- src/ > ../../patches/cycles-gfx803/NNNN-name.patch
```

The current patch set is in `../patches/cycles-gfx803/`.

## Where to look when something breaks

| Symptom | Where to look |
|---|---|
| `HIP backend requires AMD RDNA graphics card or up` | `CYCLESRX_GFX8=1` is not set (env.bat) |
| `HIP hipcc compiler not found` | `HIP_ROCCLR_HOME` is not set (env.bat) |
| `error STL1000: expected Clang 22 or newer` | the hipcc wrapper did not supply the STL from VS 17.8 |
| `unknown architecture gfx803` | the wrong clang is used (17.x from HIP SDK 5.7.1 is required) |
| The kernel takes 3-4 minutes to compile | normal: JIT build of the whole Cycles kernel for gfx803 |
| The process crashes with 0xC0000005 in `amdhip64.dll` | HIP 5.7 driver race (~50% of runs). Run through `work\render-retry.bat`; changing the API does not help |
| PNG is black, no errors | the kernel was built without `-amdgpu-early-inline-all`; restore the original flags of the hipcc wrapper and rebuild the cache |
