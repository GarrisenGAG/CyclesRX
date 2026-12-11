# Compatibility

## Tested configuration

| Component | Value |
|---|---|
| GPU | AMD Radeon RX 580 2048SP, gfx803 (Polaris 20) |
| CPU | Xeon E5-2650 v2, 8 cores / 8 threads |
| OS | Windows 11 Pro, build 26200 |
| Driver | Adrenalin 31.0.21925.1001, `amdhip64.dll` 10.0.3584.0 (HIP 5.7) |
| Blender | 5.3.1, Steam build |
| Kernel compiler | clang 17.0.6 from HIP SDK 5.7.1, MSVC STL from VS 17.8 |

That is the only configuration this has run on. Everything else in this
document is reasoning from that, not a test result.

## GPUs

The kit targets **gfx803**: GCN 4th generation, also called Polaris and Fiji.

- Expected to work: RX 470, RX 480, RX 570, RX 580, RX 590, R9 Fury, R9 Nano.
- The RX 580 2048SP is what was tested. The others use the same ISA and the
  same kernel, but no one has run this on them.
- Older GCN (gfx900 Vega, gfx906) and newer RDNA are not covered. Vega is
  gfx900, not gfx803; the upstream HIP backend may already accept it, but this
  project does not.

## Blender

- **Blender 5.3.x** only. The kernel is compiled from the Cycles sources that
  ship inside Blender 5.3.0 and the `KernelGlobals` ABI is version-specific.
  A 5.3.1 update will most likely work; 5.4 will not without rebuilding the
  kernel.
- Both the Steam build and the official installer layout are supported. The
  installer needs the `scripts/addons_core/cycles` directory to exist.

## Features

| Feature | Runs on | Status |
|---|---|---|
| Path tracing: surface, volume, direct lighting | GPU | works |
| Image textures, procedural textures, bump | GPU | works |
| Subdivision, displacement | GPU | works |
| Volumes (Principled Volume, world volume) | GPU | works |
| Hair curves, point clouds | GPU | works |
| Motion blur, AOV passes, shadow catcher, light tree | GPU | works |
| Compositor, color management, output | CPU | works (normal Blender path) |
| OIDN denoising | CPU | works; the GPU build of OIDN does not support gfx803 |
| OSL | CPU | not enabled in this kernel build |
| HIP-RT / hardware ray tracing | — | impossible on gfx803 (no RT cores) |
| Multi-GPU | GPU | untested (one card available) |
| Baking, light linking | GPU | untested, but they use the same kernels |
| Viewport rendering | GPU | works through the normal Cycles device path |

The twelve-feature test scene (`verify_features.py`) covers image and procedural
textures, UV unwrapping, subdivision, bump, volumes, hair curves, point clouds,
motion blur, AOV passes, shadow catcher, six lights and the compositor. On the
test machine it produced 12/12 features on both GPU and CPU, with a maximum
difference of 5/255 on 0.02 % of pixels.

## Performance

Full process time, RX 580 against a Xeon E5-2650 v2 (8 threads). The GPU
numbers include retries after driver crashes.

| Scene | GPU | CPU | Speedup |
|---|---|---|---|
| monkey flat, 1280×720, 256 spp | 10.7 s | 48.8 s | 4.6× |
| monkey flat, 800×500, 256 spp | 8.0 s | 26.5 s | 3.3× |
| cube + sky (Hosek-Wilkie), 800×500, 256 spp | 5.9 s | 8.6 s | 1.5× |
| cube volume, 800×500, 64 spp | 8.7 s | 11.0 s | 1.3× |
| feature scene, 320×200, 32 spp | 4.6 s | 8.0 s | 1.7× |

The fixed cost of starting a GPU process is about 4.5 s in the standalone
renderer (module load and kernel setup) and under a second in Blender with the
precompiled kernel. On small frames it dominates; on the 256-spp monkey frame
the render alone is about 8× faster than the CPU.

## Known limitations

1. **Shadows are wrong on the GPU.** The shadow-ray traversal returns false
   hits, so lit surfaces can render with no direct light at all — 83 % of a
   plain lit plane is black, and 99.8 % when the light is overhead. Everything
   else in the frame matches the CPU bit for bit with shadow casting off. Not
   fixed; see [the shadows](how-it-works.md#the-shadows). Until then, render
   final frames on the CPU.
2. **The driver race is worked around, not solved.** The shim patches one
   function inside the loaded driver and skips the bad `release()`. That costs
   about 44 MB/h of leaked driver objects on a long render, and it depends on
   the driver build: the installer finds the function by a fingerprint of its
   prologue and warns if it is missing. `Render-Retry.cmd` still exists for
   builds where the hook does not apply.
3. **Kernel build without early inlining produces a black frame.** The kit's
   kernel is built correctly; if you rebuild it yourself, keep
   `-amdgpu-early-inline-all=true` (the wrapper does).
4. **Register/block-size tuning does not work on this runtime.** 256 threads
   with 128 VGPRs compiles but fails to launch. The upstream 1024 threads /
   64 VGPRs is the working configuration.
5. **No GPU denoising.** OIDN 2.x has no gfx803 device. CPU denoising is fine.
6. **No OSL.** The kernel is built with `WITH_CYCLES_OSL=OFF`; OSL scenes
   render without OSL.
7. **No viewport interop layer.** Frames reach the viewport through Blender's
   normal copy path, not through a GPU/GL interop texture. It works; it is not
   the zero-copy path new cards get.
8. **Steam updates replace Blender.** Re-run the installer after an update. It
   compares the SHA-256 of `blender.exe` against the kernel metadata and warns
   when the binary changed, because the file version (`5.3`) does not change
   between patch releases.
