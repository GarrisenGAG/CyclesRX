# Strategy: how to bring Cycles to life on gfx803

## 1. Experiments already run

All on this machine, code in `tools/`.

| # | Experiment | Result |
|---|---|---|
| 1 | OpenCL: platform, device, extensions | OK: `Ellesmere`, OpenCL 2.0 AMD-APP 3584.0, 32 CU, `cl_khr_subgroups`, `cl_khr_fp16`, no SPIR-V |
| 2 | OpenCL: compile and launch a kernel (FMA loop) | OK: build 51 ms, **1048.7 GFLOP/s** fp32 |
| 3 | HIP: device enumeration by the 5.7 driver runtime | OK: 1 device, `AMD Radeon RX 580 2048SP`, 8 GiB |
| 4 | **HIP: load and execute a gfx803 code object** | **OK**: `hipModuleLoadData`/`GetFunction`/`LaunchKernel`/`Synchronize`/`Memcpy` → result `42.0` |
| 5 | Compiling the full Cycles 5.3 kernel (`kernel/device/hip/kernel.cpp`) with clang 17 for gfx803 | **Blocker**: device compilation pulls in the host STL (`hip_fp16.h` → `<algorithm>` → MSVC STL). Needs device libc++/HIP headers from a full SDK, or a thin shim |

Experiment 4 is the key one. It means **the driver HIP runtime accepts code objects
built for gfx803 by a third-party compiler**, even though AMD does not officially support
these cards. So the Cycles kernels (220k lines of C++) do not have to be rewritten.

Experiment 5 shows where it actually hurts: not in the kernels, in the toolchain. The compiler needs
(a) correct HIP device headers instead of the host STL and (b) device-libs (ocml/ockl) with
`sinf/cosf/powf/expf` and the like, built for gfx803.

## 2. Options

### A. HIP bridge (recommended)

Keep all Cycles kernel code. Change only the device layer and the toolchain.

```
Cycles 5.3 (as is)
   └─ device/hip/  ← drop the cc>=10 gate, allow JIT for gfx803
        └─ clang/hipcc on LLVM ≤ 17 (gfx803) + device-libs for gfx803
             └─ amdhip64.dll 5.7 from the driver  ← ALREADY WORKS (exp. 4)
```

Pros:
- ~220k lines of kernels untouched; the upstream diff is tens of lines.
- Only one backend breaks, the others are unaffected.
- Easy to maintain: we follow upstream Cycles, the patch is small.
- The same code later goes to Linux (the community-patched HIP runtime there is even more alive).

Cons / risks:
- Needs its own toolchain: LLVM 17 + device-libs built for gfx803 (or HIP SDK 5.7.1,
  which has LLVM 15/16 inside, so less building, but you have to check that its
  `amdgcn/bitcode` has gfx803-compatible device-libs).
- AMD does not guarantee `ocml` math accuracy on gfx803, so it has to be compared with the CPU.
- The driver may behave unstable (we run code down an "unofficial" path);
  needs a stress test and TDR settings.
- `WITH_HIPRT=OFF` (no hardware RT), a megakernel on GCN may be slow,
  so block/register sizes have to be tuned for wave64.

Estimate (once the toolchain exists): 1-2 weeks to the first image, 1-2 months to
"usable".

### B. OpenCL backend (port from 2.93)

Bring OpenCL back as a full backend: adapt `device/opencl/*` from Cycles 2.93 to the
new `Device` architecture, compile the kernels with the driver's own OpenCL compiler.

Pros:
- The driver compiler definitely knows gfx803 (exp. 1-2), no ROCm needed.
- Works on Windows and on Linux (Mesa Clover/Rusticl or legacy amdgpu-pro).

Cons:
- **The 5.3 kernels are C++**: 209 templates, 302 classes/structs, 80 operator overloads
  in `util/types_*`. OpenCL C 2.0 will not swallow that. So either bring the kernels back to a
  C-compatible subset (months of work and permanent fork maintenance) or drag in
  the old 2.93 kernels and lose all new features.
- The driver compiler is slow (a big kernel takes minutes), a binary cache is needed.
- The OpenCL path in upstream has been dead since 2021, so we would be the only ones maintaining it.

Estimate: 3-6 months to a working state, high risk of sinking.

### C. Vulkan compute (future)

Build the kernels to SPIR-V (clspv/LLVM), write a Vulkan backend. One path for all
vendors and old cards. But: no subgroup guarantees on GCN through Vulkan, a huge amount of
work, shader debugging. Estimate: 6-12 months. We keep it as a direction, not as a plan.

### D. "Works today" (not our path, but worth knowing)

- **Blender 2.93 LTS + OpenCL**: the last version with an OpenCL backend. On this machine
  it will work once the ICD is registered (`amdocl64.dll` is there, the registry key is not).
- CPU render + OIDN denoise: 8 threads, slow but no surprises.

## 3. Decision

**Main path is A (HIP bridge).** It rests on an already verified fact (exp. 4) and
minimises rewriting. **Fallback is B**, if the gfx803 toolchain turns out
impassable (say, device-libs will not build or the driver starts crashing on complex
kernels).

Work order and acceptance criteria: `docs/05-roadmap.md`.

## 4. What counts as "success"

1. `cycles` (standalone) with `--device HIP` renders a test scene on the RX 580 and the result
   matches the CPU render within noise.
2. Speed ≥ 50 % of Blender 2.93 OpenCL on the same scene (that is the bar of "no worse than
   5 years ago"), then tuning.
3. The patch to upstream Cycles is small and maintainable (gate + arch + build).
4. Reproducible build: one script installs the toolchain, builds Cycles and runs a smoke test.

## 5. P1 results (December 1, 2026, second half of the day)

The toolchain is built and **verified on a real Cycles kernel**, with no kernel rewriting:

| Step | Result |
|---|---|
| HIP SDK 5.7.1 for Windows (ROCm components only, no driver) | installed, `clang 17.0.0` (AMD build), device-libs in `amdgcn/bitcode` |
| Compiling `kernel/device/hip/kernel.cpp` for gfx803 | **OK**, 5.3 MB code object, 3 min 17 s |
| Loading the module with driver HIP 5.7 | **OK** (`hipModuleLoadData`) |
| Finding the entry point `kernel_gpu_integrator_intersect_closest` | **OK** (`hipModuleGetFunction`) |

### Two pitfalls and their fixes

1. **MSVC STL 14.52 is incompatible with clang 17.**
   `yvals_core.h` demands "Clang 22 or newer" (`error STL1000`), and HIP SDK 5.7
   is built with clang 17. Fix: put the STL headers from **VS 17.8**
   (`microsoft/STL`, tag `vs-2022-17.8`) in front through `-isystem`. Works without touching
   the system Visual Studio.
2. **`hipcc --genco` is missing from the AMD build** (it is a ROCm patch that the
   Windows clang build does not have). Fix: our own wrapper `tools/toolchain/hipcc/hipcc.py`,
   which turns a `hipcc ... --genco src -o out` call into
   `clang++ -x hip --rocm-path=... --cuda-device-only -O2 -isystem <oldstl> -c src -o out`.
   The resulting clang bundle is accepted by the driver runtime directly.

The wrapper is wired into Cycles through `HIP_ROCCLR_HOME` (hipew looks for
`$HIP_ROCCLR_HOME/bin/hipcc` and runs it through perl), system files untouched.

### What this means

- The upstream patch is **one function**, `hipSupportsDevice()` (see
  `patches/cycles-gfx803/0001-hip-allow-gfx8.patch`), behind an env flag.
- Cycles kernels build for gfx803 without a single source edit.
- What remains is to build Cycles with this toolchain and render a scene (P2).

## 6. Two more gates on the way to a render (found during the build)

1. **Runtime name.** Cycles 5.3 is built against HIP 6 and loads
   `amdhip64_6.dll` through hipew. The driver on this machine provides `amdhip64.dll` (HIP 5.7).
   The DLL cannot be swapped: hipew checks the version and fails.
   Fix: build option `CYCLESRX_HIP_SDK_5` (patch
   `patches/cycles-gfx803/0002-cmake-hip-sdk-5-option.patch`), it defines
   `WITH_HIP_SDK_5` and turns on the `hipew5.h` layer.
2. **Driver version check.** `hipSupportsDriver()` requires `>= 60241512` (Adrenalin 24.9.1) on Windows,
   ours is 50731541. In `CYCLESRX_GFX8=1` mode the check is skipped
   (patch `0003-hip-skip-driver-version-check.patch`).

After these two changes `cycles --list-devices` shows:
```
HIP       AMD Radeon RX 580 2048SP
CPU       Intel Xeon CPU E5-2650 v2 @ 2.60GHz
```

## 7. First render on the RX 580 (2026-12-01, evening)

`build/hip/bin/cycles.exe` was built with `CYCLESRX_HIP_SDK_5=ON`, `CYCLESRX_GFX8=1`,
`CYCLES_HIP_ADAPTIVE_COMPILE=1`. The kernel built through our hipcc wrapper
(3m17s, cache in `build/hip/bin/cache/kernels/`), loaded, and the render started.

| Scene | Result |
|---|---|
| `scene_cube_surface.xml`, 64×64, 1 spp | ✅ render finished |
| `scene_monkey.xml` with a flat background, 160×120, 4 spp | ✅ render finished, PNG written |
| `scene_cube_surface.xml` + `sky_texture` (hosek_wilkie), 160×100, 2 spp | ✅ render finished, PNG written |
| `scene_cube_surface.xml` + `sky_texture` (preetham) | ❌ crash 0xC0000005 in `SHADE_BACKGROUND` (kernel=8) |
| `scene_monkey.xml` with `sky_texture` (hosek_wilkie) | ❌ crash 0xC0000005 in `SHADE_BACKGROUND` (kernel=8), repeatable |

Bottom line: **basic GPU rendering works** (geometry, BVH, diffuse/glossy/glass, noise/checker,
flat and procedural background). The crashes are on the combination "procedural sky + complex shader graph",
so it looks like a gfx803 miscompile in the sky/BSDF branch (or a register/scratch shortage).
That is the only known blocker; everything else is ready for debugging and tests.

Launch tracing (`CYCLESRX_TRACE_LAUNCH=1`, patch `0004`) shows the
sequence `0 → 2 → 19 → 8` and a crash exactly on `8`.

Ruled out as the cause:
- device and module load work (78 kernels loaded);
- device-libs math is verified by a separate test (`sinf/expf/powf` → 2.378147, correct);
- optimisation: the crash reproduces on `-O1` and with `-amdgpu-early-inline-all`;
- other scene features (glass, noise texture, glossy, checker) render if
  the sky is replaced with a flat background.

Conclusion: the bug is localised in the `SHADE_BACKGROUND` path for a procedural sky
(Hosek-Wilkie). Next: reduce the scene to a minimal `<sky_texture>` in
`scene_cube_surface.xml` and see which code branch kills gfx803.
