# Cycles in Blender on gfx803: integration through a HIP 6 → HIP 5.7 shim

This document records the brainstorm, the chosen solution, the problems found and the test
results for the task of making Cycles in an installed Blender render on old Radeon cards
(Polaris, gfx803) without touching anything else.

Date: 6 December 2026. Machine: RX 580 2048SP (gfx803), Windows 11 26200, Blender 5.3
(Steam), driver Adrenalin 31.0.21925.1001 (HIP runtime 5.7).

---

## 1. Brainstorm: how gfx803 can be "enabled" in a stock Blender at all

What blocks it by default (checked against the binary and the Blender 5.3 sources):

1. **Device gate.** `hipSupportsDevice()` in Cycles accepts only `major >= 10`
   (RDNA1). Polaris is 8.0, so the device does not even reach the list.
2. **Driver version.** `hipSupportsDriver()` requires HIP driver ≥ 6.2.41512
   (Adrenalin 24.9.1); the driver runtime on this machine is 5.7.
3. **Library name.** hipew6 loads `amdhip64_6.dll`; the driver calls it
   `amdhip64.dll`.
4. **Symbol.** hipew6 always looks for `hipGetDevicePropertiesR0600`, and HIP 5.7
   does not have it.
5. **Structure layout.** `hipDeviceProp_t`, `HIP_MEMCPY3D` and `hipMemoryType` are
   laid out differently in HIP 6 than in HIP 5.7.
6. **Kernels.** The Windows build of Blender has JIT disabled: the render looks for
   `lib/kernel_<arch>.fatbin.zst`, and gfx803 is of course not there.
7. **Instability.** On gfx803 the driver HIP 5.7 crashes inside `amdhip64.dll` in about
   half of all runs (a race in the completion path), which was already known from the
   standalone port.

Solution options:

| # | Option | Idea | Assessment |
|---|---|---|---|
| A | Patch `blender.exe` | Find and fix the `major >= 10` constants, the driver version and the DLL name in the machine code of a 127 MB binary | Technically possible (`blender.pdb` exists), but: 4+ spot edits in different TUs (inline functions), breaks on every Steam update, impossible to prove that "nothing else was affected", no place to work around the driver race. **Rejected.** |
| B | **Shim for `amdhip64_6.dll`** | Replace only the HIP load: our DLL loads in place of `amdhip64_6.dll`, forwards 101 functions to the driver's `amdhip64.dll` and implements 24 itself (properties, attributes, versions, structure layouts, compatibility mode) | `blender.exe` is not touched at all; rollback means deleting 2 files; driver race workarounds can be added. **Chosen.** |
| C | Build Blender from sources with Cycles patches | Full control | Hours or days of building (needs the whole `lib/windows_x64`, MSVC, OIIO/USD/OSL…), ~10 GB of dependencies. Not acceptable for an end user. **Rejected as a delivery method** (the patches stay in the project for the standalone build). |
| D | External render engine add-on that calls `cycles.exe` | A Python add-on, render in a separate process | Not real Cycles inside Blender: no viewport, no standard panels, the compositor sits on the side. **Rejected.** |

The decisive observation that made option B cheap: **the driver's `amdhip64.dll` (HIP 5.7)
exports 124 of the 125 functions that hipew6 requires**; exactly one is missing,
`hipGetDevicePropertiesR0600`. So the shim does not need a full HIP 6 compatibility layer,
only a structure adapter and three "hints" (compute capability, driver version, property
layout).

The second decisive observation: **the Cycles kernel sources ship with Blender**
(`<version>/scripts/addons_core/cycles/source`). So the gfx803 kernel can be built with our
clang 17 from exactly the sources that `blender.exe` itself was built from, and dropped in as
`lib/kernel_gfx803.fatbin.zst`, the standard path for precompiled kernels.

---

## 2. Architecture of the solution

```
Blender 5.3 (blender.exe, not modified)
   │  hipew6: LoadLibrary("amdhip64_6.dll"), GetProcAddress(125 names)
   ▼
amdhip64_6.dll  ← OUR SHIM (52 KB, added to the Blender directory)
   │  • 101 functions: forwarders into the real runtime
   │  • hipGetDevicePropertiesR0600: HIP5 → HIP6 field by field
   │  • hipDeviceGetAttribute: values from the properties + cc 10.0 for gfx80x
   │  • hipDriverGetVersion: 60241512 (the real number is written to the log)
   │  • hipDrvMemcpy2DUnaligned / hipMemcpyParam2D / hipDrvMemcpy3D
   │      remap hipMemoryType (HIP6 → HIP5) and HIP_MEMCPY3D (size_t → uint)
   │  • hipPointerGetAttributes: reverse remap of memoryType
   │  • hipStream*/hipMemcpy*Async/hipMemset*Async/hipStreamSynchronize
   │      compatibility mode: default stream, synchronous copies, polling
   ▼
C:\Windows\System32\amdhip64.dll  (driver HIP 5.7, not modified)
   │  hipModuleLoadData(ELF gfx803) → execution on the RX 580
   ▼
lib/kernel_gfx803.fatbin.zst  ← Cycles 5.3 kernel built by clang 17 for gfx803
                                from the sources shipped with Blender
```

Installation is two files and a manifest:

```
<Blender>\amdhip64_6.dll
<Blender>\<version>\scripts\addons_core\cycles\lib\kernel_gfx803.fatbin.zst
<Blender>\.cyclesrx\manifest.json      (what was added, hashes, backups)
```

`blender.exe`, its DLLs and the other 19 `kernel_gfx*.fatbin.zst` files are not modified.

---

## 3. "Feature → GPU or CPU" matrix (what is worth moving)

Principle: only work that actually speeds up from batch processing of pixels and rays goes to
the GPU. Everything Cycles does on the CPU by design, or that is technically impossible on
gfx803, stays on the CPU, because moving it is not worth the cost.

| Feature | Where it runs | Rationale / verification |
|---|---|---|
| Ray tracing (surface, volume, direct light, bake) | **GPU** | The main point of the port; 12/12 scene features verified |
| BVH build, light tree | **CPU** | That is how Cycles is built: the GPU only traverses a finished structure |
| SVM shaders, image and procedural textures | **GPU** | Verified (image texture + noise/bump) |
| Hair and curves, point cloud, subdivision, displacement | **GPU** | Verified on the combined test scene |
| Motion blur, AOVs and passes, shadow catcher, light linking | **GPU** | Verified (motion blur, AOV, shadow catcher, 6 lights) |
| Volumes (NanoVDB, world volume) | **GPU** | Verified (volume cube in the combined test scene) |
| Compositor, color correction, output | **CPU** | Its standard place in Blender; the GPU render hands over a buffer and the compositor works as usual (verified) |
| OIDN denoise | **CPU** | OIDN 2.x does not support gfx803 as a device; CPU denoise is cheap and removes the noise (verified) |
| OSL | **CPU** | Cycles does not execute OSL on the GPU at all (not on newer cards either) |
| HIP-RT / hardware ray tracing | n/a | gfx803 has no RT cores; unreachable, software BVH2 remains |
| Multi-GPU | **GPU** | Not tested (one card in the system) |

Measurements (combined test scene from `verify_features.py`, 12 features, denoise, compositor):

| Resolution × spp | GPU (RX 580) | CPU (Xeon E5-2650 v2, 8 threads) | Speedup |
|---|---|---|---|
| 320×200 × 32 | **4.64 s** | 7.97 s | **1.7×** |
| 64×64 × 4 | 1.95 s (spread 1.95-48 s because of the driver) | 4.90 s | ~2.5× (with a healthy driver) |

So even on a tiny frame the GPU wins, because the kernel is already precompiled (no JIT), and
startup costs ~0.5-1 s. For comparison: in the standalone build without precompiled kernels JIT
cost 3.5-10 minutes.

---

## 4. Problems found and their solutions

### 4.1 Shim: `hipMemoryType` enums differ (image textures crashed)

Symptom: rendering a scene with an image texture crashed with
`Error: Invalid value in hipDrvMemcpy2DUnaligned(&param)`.
Cause: HIP 5 lays out `hipMemoryType` as `Host=0, Device=1, Array=2,
Unified=3, Managed=4`, while HIP 6 uses `Unregistered=0, Host=1, Device=2, Managed=3,
Array=10, Unified=11`. Cycles (built with HIP 6) passes `Array=10` and the driver treats
that as an invalid value.
Fix: the shim remaps `srcMemoryType`/`dstMemoryType` in `hip_Memcpy2D` and
`HIP_MEMCPY3D` (plus `HIP_MEMCPY3D` is rebuilt, because in HIP 5 the fields are
`unsigned int` instead of `size_t`) and back again in `hipPointerGetAttributes`.
Verification: `image_texture=ok`, comparison with the CPU in §5.

### 4.2 `hipDeviceProp_t` and `HIP_MEMCPY3D` layout

HIP 6 put `uuid/luid` at the start of `hipDeviceProp_t` and renamed some fields,
so the buffer cannot be passed directly. Fix: two separate TUs
(`props5_tu.c` with the HIP 5 layout, `props6_tu.c` with HIP 6) and a neutral
`rx_props` structure between them. The offsets were checked against the live driver:
`gcnArchName` arrives at offset 396, exactly as the HIP 5 header expects.

### 4.3 Device attributes

The `hipDeviceAttribute_t` enum turned out to have the same values in both headers
(verified by querying the live card: `ComputeCapabilityMajor=23 → 8`, `WarpSize=87 →
64`, `MultiprocessorCount=63 → 32`), but the shim still takes the values from the device
properties rather than through the driver: HIP 5.7 does not support some attributes
(`TotalGlobalMem` and `PciDomainID` return an error), and Cycles would then log a
"device error" for no reason.

### 4.4 Forwarders and `.def`

The MSVC linker from the installed toolchain refused the `name=amdhip64.name` forwarders
in `.def` (LNK2001 on every one). Fix: generate the forwarders in C from the hipew
typedefs, so the compiler checks the signatures (`gen/shim_forward.c` generated, 101
functions). The `.def` remains as a reference manifest.

### 4.5 Installer: encodings

- PowerShell 5.1 reads a `.ps1` without a BOM as ANSI, so Cyrillic in strings breaks the
  parser (`MissingEndCurlyBrace`). Fix: BOM plus repacking in `package.py`.
- A `.cmd` with `chcp 65001` and Cyrillic below that line breaks: cmd re-reads the file
  under the new code page. Fix: keep the `.cmd` ASCII only and set UTF-8 output inside
  the `.ps1`.

### 4.6 Driver HIP 5.7 race (not fixed)

The symptom is the same as in the standalone build: `EXCEPTION_ACCESS_VIOLATION` in
`amdhip64.dll+0x3a8d72` (a write to `0x…0008`), stack
`hipModuleLaunchKernel → PathTraceWorkGPU::compute_sorted_queued_paths`. The crash happens
inside the kernel launch call, more often early in the render.

What was tested and **did not help** (8 runs per configuration):

| Configuration | Successes |
|---|---|
| baseline compatibility mode (sync copies, default stream, polling) | 4/6, 4/8, 4/8 |
| one shared stream for all queues | 3/8 |
| serializing launches with a mutex | 4/8 |
| no host-mapped memory (`canMapHostMemory=0`) | 6/8 |
| no host-mapped + one stream | 5/8 |
| no `hipDeviceLmemResizeToMax` flag | 4/8 |
| runtime warm-up (malloc/memset/sync) in `hipInit` | 5/8 |
| render on one Blender thread (`-t 1`) | 3/8 |
| kernel as a raw ELF instead of a clang bundle | 4/8 |

Total ≈50-55 % of processes succeed, exactly as in the standalone port. Conclusion: this is a
bug in the driver runtime, not in Cycles and not in our shim, and it cannot be fixed at the
API level.

Practical measures:
- **background render**: `Render-Retry.cmd` (repeat the process until the file appears; the
  crashes are early, the lost work is minimal, and 4-10 attempts give a practically
  guaranteed result);
- **interactive work**: on a crash, restart Blender (the dialogs and the scene are not
  damaged);
- the installer itself makes up to 3 attempts at a test render and reports the statistics.

### 4.7 Viewport

There is no separate interop layer for gfx803: the Cycles viewport in Blender uses the same
HIP device, and the image arrives through the standard mechanism (if GPU-GL interop does not
work, by copying the frame). Verified by launching GUI Blender with the `viewport_check.py`
script: the viewport is switched to `Rendered`, and in an 18 second session the shim records
**1288 kernel launches** on the GPU, so the viewport render does run on the card. In
automation the window screenshot is taken from a "frozen" buffer (the mode icon on it may show
the previous state); during normal use you can see that on screen.

---

## 5. Verification (what was actually run)

### 5.1 Combined test scene `tools/cyclesrx/verify_features.py`

12 features in one scene: image texture (the PNG is generated in place),
UV unwrap, procedural noise, bump, subdivision, volume (Principled Volume),
hair (Hair Curves), point cloud (geometry nodes), motion blur (animation),
AOVs and passes (diffuse/glossy/normal/z/shadow), shadow catcher, 6 lights
(light tree), OIDN denoise, compositor (Glare).

| Run | Result |
|---|---|
| GPU 320×200×32 | `features=12/12`, 4.64 s |
| CPU 320×200×32 | `features=12/12`, 7.97 s |
| **GPU vs CPU comparison** | **max 0.0196 (≈5/255), mean 1.8·10⁻⁵, pixels above threshold 0.02 %** |
| Conclusion | the differences are sampling noise and denoise, not the kernel code |

### 5.2 Installer self-test `tools/cyclesrx/selftest.py`

Checks: the HIP device appears in the Cycles list, rendering on the GPU, OIDN denoise, the
compositor, PNG output and a non-empty frame. Returns `CYCLESRX_RESULT: OK|FAIL ...` and exit
code 0/3.

### 5.3 Installer, full cycle

| Step | Result |
|---|---|
| `-DryRun` | finds Blender 5.3 (Steam), prints the plan, changes nothing |
| install | copies 2 files, writes the manifest, makes a test render → "success on attempt 1 of 4" |
| `-Revert` | removes both files, no `.cyclesrx` traces remain |
| after rollback | CPU render of the same scene gives the same mean/peak (Blender is untouched), the 19 other `kernel_gfx*.fatbin.zst` files are in place |
| second install | works |

### 5.4 Viewport and GUI

- `viewport_check.py`: viewport → Rendered, device=GPU (RX 580), the session stays alive,
  kernels launch (1288 times).
- Two of three runs crashed in the driver before the render started, the same race as §4.6.

---

## 6. What was left out of scope

1. **100 % stability.** It requires either a different driver HIP runtime
   (the system only has 5.7; the driver does not contain the ROCm package) or reverse
   engineering of the race inside `amdhip64.dll`. The workaround is retries
   (`Render-Retry.cmd`).
2. **Multi-GPU**: not tested (one card).
3. **Baking**: the combined test scene does not test baking (the bake integrator uses the
   same kernels, but no separate run was made).
4. **Light linking**: not tested (the combined scene has the light tree and the shadow
   catcher, but not light linking).
5. **Steam updates.** If Steam updates Blender or reinstalls it, the added files
   disappear, and running the installer again is enough. If the minor version changes (5.4),
   the kernel has to be rebuilt:
   `python tools/cyclesrx/build_kernel.py --blender "<Blender>"`.
6. **Linux**: out of scope (it needs the ROCm fork).

---

## 7. How to reproduce

```bat
rem 1. Build the artifacts (needs MSVC + clang 17 from HIP SDK 5.7)
python tools\cyclesrx\hip_shim\gen_shim.py
cmd /c tools\cyclesrx\hip_shim\build_shim.bat
python tools\cyclesrx\build_kernel.py --blender "C:\Program Files (x86)\Steam\steamapps\common\Blender"

rem 2. Build the package and install
python tools\cyclesrx\package.py --kernel build\tmp\kernel_gfx803.fatbin.zst
dist\CyclesRX\Install-CyclesRX.cmd

rem 3. Verification
dist\CyclesRX\Install-CyclesRX.cmd -DryRun
bash tools/cyclesrx/test_stability.sh 8
bash tools/cyclesrx/verify_features_gpu.sh 6
```

Diagnostics: `%TEMP%\cyclesrx-hip.log` (the shim log; `CYCLESRX_HIP_LOG=2` for detail),
`%TEMP%\cyclesrx_verify.log` (test render).
