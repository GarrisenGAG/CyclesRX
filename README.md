# CyclesRX

Cycles GPU rendering on AMD Polaris (gfx803) in Blender 5.3.

AMD dropped gfx803 from ROCm in 4.5 and from LLVM in 18, which left Polaris
cards without a Cycles GPU path. The HIP runtime that ships with the normal
Adrenalin driver is still HIP 5.7, and that runtime still executes gfx803 code
objects. I checked that before writing anything else. CyclesRX is what came
out of it: a small `amdhip64_6.dll` that translates what Blender's Cycles asks
for into what the driver exposes, plus a Cycles kernel compiled for gfx803.
Blender itself is not modified: two files are added, and the installer can
remove them again. One optional switch also rewrites a gate inside
`blender.exe`, and it keeps a copy of the original to undo that.

Tested on one machine: RX 580 2048SP (gfx803), Windows 11 build 26200, Adrenalin
31.0.21925.1001 (HIP 5.7), Blender 5.3.1 from Steam. Every number below was
measured there, not estimated.

## What works

Path tracing (surface, volume, direct lighting), image and procedural textures,
subdivision and displacement, volumes, hair curves, point clouds, motion blur,
AOV passes, shadow catcher, light tree, compositing, and OIDN denoising on the
CPU.

The feature scene in `tools/cyclesrx/verify_features.py` turns on twelve of
those at once. At 320×200 and 32 samples it renders in 4.6 s on the RX 580 and
7.97 s on a Xeon E5-2650 v2 (8 threads). The images differ by at most 5/255 on
0.02 % of pixels, which is sampling noise and denoising, not a different integrator.

That gap is small because the frame is small: GPU start-up costs half a second
to a second even with a precompiled kernel. On a normal render it looks like
this (full process time, including scene load):

| Scene | GPU | CPU | Speedup |
|---|---|---|---|
| monkey flat, 1280×720, 256 spp | 10.7 s | 48.8 s | 4.6× |
| monkey flat, 800×500, 256 spp | 8.0 s | 26.5 s | 3.3× |
| cube + sky (Hosek-Wilkie), 800×500, 256 spp | 5.9 s | 8.6 s | 1.5× |
| cube volume, 800×500, 64 spp | 8.7 s | 11.0 s | 1.3× |

The GPU column was measured with the release() hook in place, so it no longer
includes retries. Measuring only the render
itself on the 256-spp monkey frame gives about 2.8 s against 23 s on the CPU,
so roughly 8×; the fixed start-up is what eats the advantage on small frames.

## The catch

Two things are wrong on gfx803, and both come from the driver side rather than
from Cycles.

**The crash is worked around.** About half of all GPU processes used to die
with an access violation inside `amdhip64.dll`, always at the same offset
(`+0x3a8d72`): a reference-count increment on a pointer whose low 32 bits are
zero. The shim now finds that `release()` by a 48-byte fingerprint of its
prologue and skips calls that carry a garbage pointer. Three hundred processes
in a row then exited cleanly, and a headless soak rendered 96 frames over eight
hours without a failure. The cost is a leak: every skipped release leaves one
driver object behind, about 44 MB per hour of rendering. The result is written
to `%TEMP%\cyclesrx-hook.status`; on another driver build, where the
fingerprint is missing, the installer warns instead of failing quietly, and
`Render-Retry.cmd` still covers that case.

**The shadows are not.** The shadow-ray traversal returns false hits, so lit
surfaces can render with no direct light at all: 83 % of a plain lit plane,
99.8 % with the light directly overhead, against 0 % on the CPU. With shadow
casting switched off the GPU frame matches the CPU bit for bit, so the rest of
the pipeline is correct. What has been ruled out is listed in
[docs/how-it-works.md](docs/how-it-works.md#the-shadows). Until it is fixed,
render final frames on the CPU and use the GPU for previews.

The crash section below keeps the retry wrapper for builds where the hook does
not apply. Crashes happen in the first seconds, so a retry costs little:

```bat
Render-Retry.cmd scene.blend out.png 6
```

## Requirements

- Windows 10/11 x64.
- An AMD gfx803 card: RX 470/480/570/580/590, R9 Fury/Nano. This was built on
  an RX 580 2048SP; the others run the same ISA, but I have not tested them.
- An Adrenalin driver whose HIP runtime is 5.7 (31.0.21925.1001 here). Drivers
  that moved to HIP 6 are untested.
- Blender 5.3.x. The kernel is compiled against the Cycles sources shipped with
  5.3.1; another minor version needs a kernel rebuild. The installer compares
  the SHA-256 of `blender.exe` with the kernel metadata, because the file
  version (`5.3`) is identical across patch releases.
- A Steam install or a regular one. The installer checks Steam libraries,
  `Program Files`, the registry and `PATH`.
- Nothing else for the exe: it is .NET Framework 4.x, which ships with Windows
  10 and 11.

## Install

Get it from [Releases](https://github.com/GarrisenGAG/CyclesRX/releases).

`CyclesRX-Setup-1.0.0.exe` is one file with the kernel and the shim inside. Run
it, look at the path it found, press `Install`. The window has one path field:
it is filled with the Blender that was found, and you can type or pick another
folder. `Patch interop` is off by default and removes the viewport interop gate
in `blender.exe`, leaving `blender.exe.cyclesrx-orig` next to it to undo that.
`Remove` needs a second click, then the original files come back from
`<Blender>\.cyclesrx\backup`.

For scripted runs the same exe takes `/install`, `/uninstall` and `/selftest`.

`CyclesRX-1.0.0.zip` holds the same payload plus the PowerShell installer if you
want to read the scripts: `Install-CyclesRX.cmd` finds Blender, prints the plan,
copies the two files and renders a test frame. `-DryRun` shows the plan without
touching anything, `-Blender "<path>"` points it at one installation, `-Revert`
puts everything back.

Then in Blender: `Preferences → System → Cycles Render Devices → HIP`, and
`Render Properties → Device → GPU Compute`.

What gets added:

```
<Blender>\amdhip64_6.dll
<Blender>\<version>\scripts\addons_core\cycles\lib\kernel_gfx803.fatbin.zst
```

`blender.exe` and the other nineteen `kernel_gfx*.fatbin.zst` files are
untouched, unless you tick `Patch interop`, which rewrites one function and keeps
the copy. The installer needs write access to the Blender directory, so a
`Program Files` install will ask for elevation.

## How it works

Blender 5.3 loads `amdhip64_6.dll` through hipew6 and needs 125 HIP functions
from it. The driver's runtime is `amdhip64.dll` (HIP 5.7) and exports 124 of
those names; the missing one is `hipGetDevicePropertiesR0600`. The shim
forwards 101 calls straight through and implements 24: struct translation
(HIP 6 and HIP 5 disagree about `hipDeviceProp_t`, `hipMemoryType` and
`HIP_MEMCPY3D`), device attributes, a driver version that passes Cycles' check,
and a compatibility mode built around the crash above (default stream,
synchronous copies, polling instead of blocking waits).

The kernel is an ordinary Cycles build: clang 17 from HIP SDK 5.7.1, the same
flags Cycles would use, compressed with zstd. It takes about 3.5 minutes to
build and weighs 5.3 MB before compression. Blender's Windows build cannot JIT
kernels, which is why it has to exist as a file in the first place.

More detail, including the seven gates that keep gfx803 out of Cycles and what
each part of the shim does: [docs/how-it-works.md](docs/how-it-works.md).

## Building from source

Artifacts are reproducible from the repository; the release zip is just
`package.py` output.

```bat
rem optional: regenerate the shim's generated files from a Cycles tree
python tools\cyclesrx\hip_shim\gen_shim.py --cycles C:\path\to\cycles

rem build the shim (needs MSVC x64 and the generated files above)
cmd /c tools\cyclesrx\hip_shim\build_shim.bat

rem build the kernel from the sources inside an installed Blender (clang 17)
python tools\cyclesrx\build_kernel.py --blender "C:\Program Files\Blender Foundation\Blender 5.3"

rem assemble dist\CyclesRX
python tools\cyclesrx\package.py --kernel build\tmp\kernel_gfx803.fatbin.zst
```

The kernel build needs HIP SDK 5.7.1 (ROCm components only. Installing its
driver over Adrenalin will break the thing this project relies on), an MSVC STL
from Visual Studio 17.8, and a zstd compressor. [docs/building.md](docs/building.md)
has the exact versions and the reasons.

## Troubleshooting

| Symptom | What it means |
|---|---|
| Blender exits with `0xC0000005`, no render | The release() hook did not install. Check `%TEMP%\cyclesrx-hook.status` (`installed=0` means another driver build); `Render-Retry.cmd` covers that case. |
| Lit surfaces render black, shadows look wrong | The shadow-traversal defect. Render the final frame on the CPU. |
| No HIP device in Preferences | The shim is not being loaded. Check that `amdhip64_6.dll` sits next to `blender.exe`, then look at `%TEMP%\cyclesrx-hip.log`. |
| `HIP backend requires AMD RDNA graphics card or up` | That message is from an unpatched standalone build. In Blender it means the shim did not load. |
| Black frame, no errors | The kernel was built without `-amdgpu-early-inline-all`, or from a different Blender version. Rebuild it. |
| Installer cannot find the Cycles folder | The Blender build does not ship `scripts/addons_core/cycles` (some distro builds strip it). |
| Steam updated Blender and GPU rendering stopped | Run the installer again: it checks `blender.exe` by SHA-256 and warns when the kernel no longer matches. If the minor version changed, rebuild the kernel. |
| Installer says the test render failed on all attempts | Check `%TEMP%\cyclesrx_verify.log` and `%TEMP%\cyclesrx-hip.log`; the files are installed either way. |

Environment variables understood by the shim (logging, compatibility switches)
are listed in [tools/cyclesrx/README.md](tools/cyclesrx/README.md).

## Repository layout

```
docs/                     how it works, compatibility, build instructions
patches/cycles-gfx803/    five patches for a standalone Cycles 5.3 build
tools/cyclesrx/           installer, self-test, soaks, retry wrapper, diagnostics
tools/cyclesrx/hip_shim/  shim sources and the generator for its export tables
tools/setup/              GUI installer: Setup.cs, manifest, build script
tools/toolchain/hipcc/    hipcc wrapper used for kernel builds
bench/                    minimal probes that isolate a rendering defect
```

The repository does not contain build output or a copy of Cycles. The Blender
installer needs neither: it uses the sources that Blender already ships.

## License

Project code and patches: Apache-2.0. The patches and the compiled kernel are
derived from Cycles (Blender Foundation, Apache-2.0); Blender itself is
GPL-2.0-or-later. AMD's driver and HIP runtime are proprietary and are not
redistributed here. The shim only calls them. This project is not affiliated
with the Blender Foundation or AMD.

If you try it on another gfx803 card, an issue with the GPU model, driver
version and the last lines of `%TEMP%\cyclesrx-hip.log` is genuinely useful.
