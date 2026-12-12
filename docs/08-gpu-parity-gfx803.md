# Full port of Cycles GPU features to old RX cards (gfx803): state and remaining work

This document records what the CyclesRX project already implements, and what is left
before old AMD cards (**gfx803** architecture, Polaris: RX 470/480/570/580/590, plus
R9 Fury/Nano at gfx803/gfx900) get **the whole feature set** that Cycles runs on the
GPU on newer cards (RDNA2/3/4, CDNA), at acceptable speed.

Target build: Cycles 5.3 (standalone), HIP backend, Windows 11, Adrenalin driver
31.0.21925.1001 (no ROCm), HIP SDK 5.7.1 runtime, clang 17 compiler, VS 17.8 STL.

---

## 1. What counts as a "full port"

On newer GPUs Cycles can do:

1. **Ray tracing on the GPU**: all integrators (path tracing, direct lighting,
   volume, baking).
2. **Hardware ray tracing acceleration**: HIP-RT (RDNA3+), OptiX (NVIDIA), Metal RT.
3. **GPU denoising**: OIDN on the GPU (HIP/SYCL), OptiX denoiser, Metal.
4. **Viewport rendering**: interop with OpenGL/Vulkan/Metal for the interactive window.
5. **Precompiled kernels**: instant render start (fatbin files shipped with the build).
6. **The complete scene feature set**: image textures, AOV/passes, motion blur,
   hair/curves, point clouds, subdivision, NanoVDB volumes, light tree,
   shadow catcher, baking, and so on.
7. **Multi-GPU** and distributed rendering.

"Full port to old RX" means items 1, 4, 5, 6, 7 on gfx803, plus the closest possible
approximation on 2 and 3 (hardware limits cannot be worked around).

---

## 2. What is implemented and verified on real runs

### 2.1. Render core

| Feature | Status | Evidence |
|---|---|---|
| Path tracing (surface integrator) | ✅ works | matrix 9/9, `fin_m720.png` |
| Glass, refraction, gloss | ✅ | `scene_monkey_flat.xml`, `scene_caustics.xml` |
| Caustics | ✅ | `scene_caustics.xml` (1st attempt) |
| Background: gradient/checker/noise | ✅ | renders `bggrad`, `bgchk` |
| Sky texture: Hosek-Wilkie, Preetham | ✅ | `scene_cube_sky_*.xml` |
| Volumes: cube volume (NanoVDB) | ✅ with retries | `scene_cube_volume.xml` |
| Volumes: world volume | ✅ | `scene_world_volume.xml` |
| Displacement / bump | ✅ | `scene_sphere_bump.xml` (pixel for pixel with the CPU) |
| Adaptive sampling | ✅ | log line "Adaptive sampling: min samples" |
| SVM interpreter for procedural textures | ✅ (partially) | noise/checker/gradient verified |
| BVH (built on the CPU, uploaded to the GPU) | ✅ | all scenes |
| Color correction/film/seed/samples | ✅ | CLI options, PNG output |
| OCIO view transform (standalone CLI) | ✅ since 12.12 | `CYCLESRX_OCIO_CONFIG`: PNG = `srgb(EXR)`, max 0.0020; without the config, gamma 1/2.2 |
| Cryptomatte (object matte) | ✅ since 12.12 | `verify_features.py --only-cryptomatte`: GPU=CPU, max 0.0000, overlap 0 % |
| HIP-GL interop | ✅ at API level | `interop_probe.py`: register/map/unmap, 300/300 cycles, 4.8 ms → 0.03 ms; in Blender behind `CYCLESRX_HIP_GL_INTEROP=1` |
| Multi-GPU | ⚠️ not tested | `hipGetDeviceCount` = 1, there is no second card |
| OSL | ⛔ disabled in the build | `WITH_CYCLES_OSL=OFF` |
| OIDN denoising | ⚠️ built, not verified | library found, no CLI flag |

**Acceptance matrix** (`work/test-gpu-matrix.sh`, 160×100, 8 spp, up to 8 attempts):
`pass=9 fail=0`, all 9 test scenes rendered on the GPU.

**Correctness against the CPU** (same scenes, 160×100, 8 spp):

- bump, world volume: **0 differences** across 16,000 pixels;
- cube volume: 50 pixels (0.31 %, maximum 42/255, sampling noise);
- caustics: 176 pixels (1.1 %, maximum 246, caustic noise).

### 2.2. Infrastructure

- HIP SDK 5.7.1 installed **without its driver** (the working Adrenalin install is
  untouched); the driver's `amdhip64.dll` 5.7 loads and executes gfx803 HSACO.
- Toolchain: clang 17 from the HIP SDK, VS 17.8 STL, the `tools/toolchain/hipcc`
  wrapper, builds through `work\env.bat` + `work\build-hip.bat`.
- Patches in `patches/cycles-gfx803/`:
  `0001` gate on `hipSupportsDevice`, `0002` the `CYCLESRX_HIP_SDK_5` option,
  `0003` skip the driver version check, `0004` launch tracing plus
  synchronous copies/polling/`hipStreamDefault`, `0005` volume compilation fix,
  `0006`/`0007` shadows on flat faces, `0008` GL interop behind
  `CYCLESRX_HIP_GL_INTEROP`, `0009` OCIO view transform in standalone.
- JIT kernel compilation with a cache in `build/hip/bin/cache/kernels/` (3.5 min per
  feature set, ~6 min for the volume set).
- Driver crash workaround: `work/render-retry.bat` (restarts the process),
  `work/test-gpu-matrix.sh` (matrix with retries).
- CPU reference for comparison: `build\cpu\bin\cycles.exe` (MSVC, 8 threads).

### 2.3. Performance (final build)

Full process time, CPU is a Xeon E5-2650 v2 (8C/8T):

| Scene | GPU | CPU | Speedup |
|---|---|---|---|
| monkey flat, 1280×720, 256 spp | 10.7 s | 48.8 s | **4.6×** |
| monkey flat, 800×500, 256 spp | 8.0 s | 26.5 s | **3.3×** |
| cube+sky hosek, 800×500, 256 spp | 5.9 s | 8.6 s | 1.5× |
| cube volume, 800×500, 64 spp | 8.7 s | 11.0 s | 1.3× |
| monkey flat, 16×16, 1 spp | 4.7 s | 3.4 s | 0.7× |

Pure render time, with the ~4.5 s GPU process startup taken out, is **≈8×** faster
than the CPU. On small frames the fixed startup cost (loading a 4.6 MB module,
initializing 78 kernels) outweighs the gain.

---

## 3. What works with caveats

### 3.1. Driver HIP runtime race (solved with a hook)

**Status as of December 9: the workaround exists and ships with the build.** The shim
replaces `release()` in the driver's memory; it locates the function by a 48-byte
fingerprint (`+0x3A8D60` on the verified build) and reports status in
`%TEMP%\cyclesrx-hook.status`. All 12/12 processes exited with code 0.
With a corrupted fingerprint the hook is not installed and the crash returns, so the
hook is what makes the difference. Details in `docs/12 §3`.

The original symptom description follows, kept for the record.

Symptom: `0xC0000005` (AV) in `amdhip64.dll+0x3a8d72` about 5 s after render start,
regardless of the scene; it reproduces outside Cycles as well (in a standalone
`host_launch_loop.exe` with the same HSACO). The kernel modules are byte-identical
(md5 `a5233ec7…`), so this is not Cycles code.

- Rate (before the hook): ~50 % per process (4/8 on volume 160×100, 3/6 on volume
  800×500; the 9/9 matrix passes thanks to retries).
- The crashes are always early, so lost work is minimal; restarting the process gives
  a near-certain result within 5-10 attempts.
- Tried and did not help: inline flags, limiting the number of paths,
  asynchronous/synchronous copies, pinned staging, `hipStreamDefault/NonBlocking`,
  a delayed init, 256 threads/128 registers (the last one does not launch at all:
  `Launch failed`).
- The cause is a race in the driver's completion path when it works with pageable
  memory. Only replacing `release()` fixes it (see above); on someone else's driver
  build, retries do.

### 3.2. JIT kernel compilation

- `--genco` does not work in the Windows clang build; the kernel compiles to ELF and
  loads as a clang offload bundle.
- First compilation of a feature set: 3.5 min (surface), ~6 min (volume).
- The cache invalidates when **any** file under `CYCLES_KERNEL_PATH`
  (`work/cycles/src`) is touched, because the hash covers the whole tree. To speed up
  iteration the hash needs to be narrowed to `src/kernel` (+ `src/util`).

### 3.3. Volume performance

Measured December 11 (Blender 5.3.1, precompiled kernel, cube with Principled Volume,
320×200, `bench/bench_volume.py`):

| spp | GPU | CPU | Speedup |
|---|---|---|---|
| 32 | 1.71 s | 0.98 s | 0.6× |
| 128 | 2.18 s | 4.37 s | **2.0×** |
| 512 | 4.09 s | 12.29 s | **3.0×** |

The images at 512 spp match (max 1/255 on 0.1 % of pixels, mean 3.9e-6). The only
loss is at low sample counts, where the fixed GPU process startup (~1 s of module
loading) dominates. The criterion "GPU faster than CPU on volumes at 128-512 spp" is
met; tuning the volume kernel (registers, NanoVDB layout) is still desirable but does
not block parity. The earlier 1.3× figure came from the standalone build at 64 spp and
included startup overhead.

**Before the hook appeared** (see §3.1), with crashes on ~50 % of runs, retries could
make the full time worse than the CPU; there are no crashes now, so the retry question
is closed.

---

## 4. What is NOT implemented / not verified (the gap to full parity)

### 4.1. Hardware features of newer GPUs

| Feature | On newer GPUs | On gfx803 | What remains |
|---|---|---|---|
| Hardware ray tracing (HIP-RT) | RDNA3+, CDNA | ❌ no RT cores | Out of reach on gfx803; only a software BVH is possible (already there) |
| GPU denoising OIDN (HIP/SYCL) | yes | ❌ no | Proven on 11.12: `OpenImageDenoise_device_hip.dll` ships support only for gfx902/909/90c, gfx1030-1036, gfx1100-1103, gfx1150-1152, gfx1200/1201; gfx803 is not on the list, and the library carries the string "unsupported HIP device architecture". `scene.cycles.denoising_use_gpu=True` silently falls back to CPU OIDN |
| GPU denoising OptiX/Metal | yes | ❌ | Not applicable (different vendor) |
| Viewport interop (GL/Vulkan) | yes | ❌ | Implement `graphics_interop` for HIP-GL and build Blender |
| Multi-GPU | yes | ❓ | Test 2+ cards, tile distribution |
| Precompiled kernels (fatbin) | yes | ❌ | Build `.fatbin.zst` for gfx803 and teach `compile_kernel` to find them |

### 4.2. Scene features not verified on gfx803

| Feature | Status | What is needed |
|---|---|---|
| Image textures (PNG/EXR/TIFF) | ✅ verified | `image_texture` in `verify_features.py` |
| AOV/passes (diffuse, glossy, normal, albedo) | ✅ | `aov_passes` |
| Cryptomatte | ❓ | Not tested on its own (the AOV machinery is the same) |
| Motion blur (camera/objects) | ✅ | `motion_blur` |
| Hair/curves (hair, curves) | ✅ | `hair_curves` |
| Point clouds | ✅ | `point_cloud` |
| Subdivision surface | ✅ | `subdivision` |
| Baking | ✅ | `bake` (diff 0.0000) |
| Light tree / many-light sampling | ✅ | `many_lights` |
| Shadow catcher | ✅ | `shadow_catcher` |
| Denoising (OIDN CPU) | ✅ | The standard path; GPU denoising is impossible on gfx803 (see §4.1) |
| Procedural textures (wave, voronoi, magic, musgrave, brick, …) | ✅ | Verified on 11.12: wave/voronoi/magic/brick/checker/noise, GPU vs CPU, diff mean 3e-6 (`verify_features.py --only-procedural`) |
| OCIO color management | ⚠️ off in the CLI | Enable `$OCIO`, verify |

### 4.3. Integration and platform

| Item | Status | What is needed |
|---|---|---|
| Blender 5.3 with our Cycles | ❌ | Build `intern/cycles` into Blender, apply the patches, verify a UI render |
| Viewport (interactive rendering) | ❌ | Interop + Blender events |
| Linux path | ❌ | Test the community ROCm fork (outside Windows) |
| Stability over 100/100 runs | ❌ | Fix the driver race or find a runtime version that behaves |
| Distribution (installer/archive) | ❌ | Package the build + kernel cache + scripts |

---

## 5. Roadmap to full parity

### Stage 1. Stability (critical)

1. Localize the race: build a minimal repro (`host_launch_loop`) that turns HIP calls
   on step by step, and test different `amdhip64.dll` versions (5.7.0/5.7.1/6.x) for
   compatibility with gfx803.
2. Test the "driver + pageable staging" hypothesis with a fully pinned path (already
   tried, it hangs; a different mechanism is needed, for example `hipMemcpyAsync` into
   a separate thread with an event).
3. Criterion: 100 consecutive runs without a crash on the 9-scene matrix.

### Stage 2. Speed and startup

1. Kernel precompilation: build ELF for every feature set, pack it into `.fatbin.zst`,
   teach `compile_kernel` to look for them (right now it looks at `lib/*.fatbin.zst`).
2. Narrow the cache hash to `src/kernel` + `src/util`, so edits to host code stop
   invalidating kernels.
3. Kernel tuning: 1024 threads/64 VGPR is the working point; test 512/96, 1024/80;
   measure spills and volume time.

### Stage 3. Scene features

For each item from §4.2: scene, run, compare with the CPU, fix. Priority: image
textures, AOV, motion blur, hair, subdivision, baking, light tree.

### Stage 4. Denoising

1. Verify OIDN CPU on the CPU device (already built).
2. Find out whether OIDN 2.x supports a SYCL device on gfx803 (the supported GPU list
   is short; probably not).
3. If not, keep CPU denoising as the standard path.

### Stage 5. Blender and the viewport

1. Build Blender 5.3 with the `patches/cycles-gfx803/` patches.
2. Implement `graphics_interop` (HIP-GL) for the viewport.
3. Verify interactive rendering and F12.

### Stage 6. Multi-GPU and Linux

1. Test 2+ cards (tiles, memory).
2. Linux: the community ROCm fork / ROCm 6.x with gfx803 patches.

---

## 6. Readiness criteria (checklist)

- [x] 100/100 runs without crashes: **300/300** (`bench/stability_300.json`, December 9).
- [x] All §4.2 scenes pass and match the CPU: **16/16** (`verify_features.py`),
      tolerance of a few pixels at 1/255.
- [x] Render start time < 1 s: precompiled kernel, ~0.5-1 s.
- [x] GPU faster than the CPU on volumes at 128-512 spp: 2.0× / 3.0× (§3.3).
- [x] Denoising verified and enabled: CPU OIDN (GPU denoising is impossible on gfx803, §4.1).
- [x] Blender 5.3 renders in the UI and in the viewport: through the shim, without
      rebuilding Blender (the viewport goes by copying; interop is not implemented).
- [ ] Multi-GPU verified: there is no second card, status "not tested".
- [x] Distribution with a precompiled kernel and an installer: `dist/CyclesRX-0.2.1.zip`.

In total: the only open checklist item is multi-GPU (it needs a machine with two
cards). Viewport interop and Linux sit outside the 1.0 criteria (see §4.3 and docs/12 §11).

---

## 7. Summary matrix "feature × newer GPU × gfx803"

| Feature | Newer GPUs (HIP/OptiX/Metal) | gfx803 (our port) |
|---|---|---|
| Path tracing | ✅ | ✅ |
| Glass/caustics | ✅ | ✅ |
| Sky texture | ✅ | ✅ |
| NanoVDB volumes | ✅ | ✅ (with retries) |
| Displacement/bump | ✅ | ✅ |
| Adaptive sampling | ✅ | ✅ |
| Procedural textures | ✅ | ✅ (wave/voronoi/magic/brick/checker/noise, verified 11.12) |
| Image textures | ✅ | ✅ (verified 11.12) |
| AOV/passes | ✅ | ✅ |
| Motion blur | ✅ | ✅ |
| Hair/curves | ✅ | ✅ |
| Point clouds | ✅ | ✅ |
| Subdivision | ✅ | ✅ |
| Baking | ✅ | ✅ (diff 0.0000) |
| Light tree | ✅ | ✅ |
| OSL | ⛔ (CPU-only on new cards too) | ⛔ |
| GPU denoising | ✅ | ❌ (OIDN HIP does not know gfx803, CPU OIDN only) |
| HIP-RT | ✅ (RDNA3+) | ❌ (no RT cores) |
| Viewport interop | ✅ | ❌ |
| Precompiled kernels | ✅ | ❌ (JIT 3.5-6 min) |
| Multi-GPU | ✅ | ❓ |
| Stability | ✅ | ✅ (`release()` hook; otherwise retries) |

---

## 8. How to check the current state

```bat
rem build
work\env.bat
work\build-hip.bat

rem matrix of all scenes with retries
bash work/test-gpu-matrix.sh

rem single render, restarted if the driver crashes
work\render-retry.bat work\cycles\examples\scene_monkey_flat.xml 256 800 500 build\tmp\out.png
```

Artifacts and measurements: `bench/results.csv`, `docs/11-full-dossier.md`.

---

## 9. Update: Blender integration and verified parity (December 6, 2026)

The next step is done: gfx803 now runs inside **a stock installed Blender 5.3**, with no
Blender rebuild and no patching of `blender.exe`. Details and the brainstorming session
are in `docs/09-blender-integration.md`, the tooling in `tools/cyclesrx/`.

In short: a shim named `amdhip64_6.dll` (HIP 6 to driver HIP 5.7 adapter, 125 exports)
plus a precompiled kernel `lib/kernel_gfx803.fatbin.zst`, built from the sources Blender
ships with itself. Install with `Install-CyclesRX.cmd`, full rollback with `-Revert`.

These items from the §4.2 matrix are now closed (verified on the GPU, compared against
the CPU in the same scene through `tools/cyclesrx/verify_features.py`):

| Feature | Before | After |
|---|---|---|
| Image textures (PNG) | ❓ | ✅ (found and fixed a `hipMemoryType` bug) |
| AOV/passes (diffuse/glossy/normal/z/shadow) | ❓ | ✅ |
| Motion blur (camera/objects) | ❓ | ✅ |
| Hair/curves (Hair Curves) | ❓ | ✅ |
| Point clouds (geometry nodes) | ❓ | ✅ |
| Subdivision + bump | ❓ | ✅ |
| Shadow catcher | ❓ | ✅ |
| Light tree (6 lights) | ❓ | ✅ |
| Volumes (Principled Volume) | ✅ | ✅ (in the same scene) |
| Denoising | ⚠️ | ✅ CPU OIDN (GPU denoising is unavailable for gfx803) |
| Compositor (Glare) in the output | ❓ | ✅ |
| Cycles viewport | ❌ | ✅ (renders on the GPU; confirmed by kernel launches in a GUI session) |
| Blender 5.3 with GPU rendering | ❌ | ✅ (F12/`-b`, viewport, compositor) |
| Precompiled kernels | ❌ | ✅ (no JIT needed, startup ~0.5-1 s) |

Overall GPU vs CPU comparison on the 12-feature scene (320×200, 32 spp, denoising):
**max 0.0196 (≈5/255), 0.02 % of pixels differ above the threshold**, and those
differences come only from sampling noise and denoising.

Still unresolved:

- **stability: SOLVED (December 9, final version)**: the cause is the HIP 5.7 driver
  calling `release()` to write an array of memory objects whose low dword is zeroed.
  The shim locates the function by a 48-byte fingerprint (`+0x3A8D60` on the verified
  build), skips the garbage pointer and writes status to
  `%TEMP%\cyclesrx-hook.status`; when the fingerprint does not match, the installer
  warns. Verified: 12/12 processes with code 0, parity with the CPU unchanged. The
  crash on exit is fixed as well (the shim was unloading before the driver teardown).
  The older `Render-Retry.cmd` workaround stays for other driver builds;
- **standalone `cycles.exe`: SOLVED (December 9)**: it builds as a HIP6 client
  (`CYCLESRX_HIP_SDK_5=OFF`), the shim is placed next to it and finds the system
  `amdhip64.dll` by absolute path on its own; rendering verified;
- **baking** and **light linking**: checks added to `verify_features.py`
  (`--only-bake`, `--only-light-linking`), the GPU/CPU run is in progress;
- **multi-GPU**: one card in the system;
- **HIP-RT**: unreachable (no RT cores);
- **viewport interop (GL/Vulkan)**: not implemented, the viewport goes through copying.

### Shadows on gfx803: cause and fix (December 11)

**Symptom.** Flat faces (plane, cube) lost all direct light on the GPU: at 1 spp the
plane came out almost entirely black, and with `light.use_shadow = False` the frame
matched the CPU bit for bit.

**Experiments** (`bench/probe2.py`, `probe4.py`, `probe6.py`; HIP enabled explicitly):

| Scene (1 spp) | Before the fix |
|---|---|
| shaded sphere | matches the CPU |
| flat sphere | black |
| plane size=2 | matches |
| plane size=5 / 10 | "ripple": 58-99 % of pixels black |
| plane size=20 | matches |
| cube | black |

Two identical runs of the same scene differed on **11 % of pixels**, so the shadow test
result was nondeterministic.

**Cause.** Shadow rays took the "opaque" path
(`integrate_intersect_shadow_opaque` → `scene_intersect_shadow` → the out-of-line
(`noinline`) `bvh_intersect` from `bvh/traversal.h`). On this driver/compiler pair that
call returns an unstable `bool`: `isect`, which is filled through a pointer to private
memory, reads as a hit at random. The inlined transparent shadow path
(`bvh/shadow_all.h`) computes correctly, proven by forcing it on (mode 34 of the
diagnostic kernel produced a frame matching the CPU bit for bit). Visibility, reading
`shadow_path.flag` from state, and `shade_shadow` are all fine (checked with modes 31
and 33).

**The fix is two patches** (`patches/cycles-gfx803/`):

- `0006-shadow-ray-offset-flat`: for flat triangles the shadow ray starts offset along
  the geometric normal (`P += Ng * 1e-4f * (1 + |P|)`), not exactly on the surface;
- `0007-shadow-transparent-path`: shadow rays always take the inlined transparent path.
  For scenes without transparent surfaces it stops at the first opaque hit
  (`throughput → 0`), so behaviour is the same.

**Verification after the fix** (GPU vs CPU):

| Scene | max diff | Pixels > 1/255 |
|---|---|---|
| plane, light from above (z = 1.5 / 5 / 50) | 3e-5 | 0.5 % (float rounding) |
| plane, light from the side (640×400) | 1/255 | 9 of 768,000 |
| cube | 0 | 0 |
| shaded / flat sphere | 1/255 | 6 of 768,000 |

Two identical runs now match bit for bit, so the nondeterminism is gone. The viewport
uses the same kernel, so the lighting artifacts in the viewport are fixed by the same
change; confirmed by a `viewport_check.py` run on 11.12: viewport `Layout/RENDERED`,
device=GPU, 16 spp, the cube is lit correctly (top bright, left face in shadow),
`splash=0`, driver `Status: OK` after the run.

A `shadow_direct` check went into the acceptance suite
(`verify_features.py --only-shadow`): plane plus point light, GPU vs CPU, failing if the
direct light disappears. Current result: `diff max=0.0000`, `mean=0.000000`.

One observation left over: `CUEW initialization failed: Error opening the library` in
the console. That is the CUDA loader, and on a machine without NVIDIA it has nothing to
open; it has no relation to HIP (devices enumerate as CPU + HIP).
