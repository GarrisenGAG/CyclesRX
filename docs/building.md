# Building

The release zip is built from this repository. You need Windows x64 and a
working MSVC install; nothing else is downloaded at build time except the tools
listed below.

## What you need

| Tool | Version | Why |
|---|---|---|
| Visual Studio 2022, C++ workload | MSVC 14.3x | compiles the shim |
| Python | 3.8+ | build scripts |
| HIP SDK for Windows | 5.7.x | clang 17 and the device libraries |
| MSVC STL from VS 17.8 | `vs-2022-17.8` tag of microsoft/STL | clang 17 cannot compile the STL in current VS (`error STL1000`) |
| zstd | any recent | compresses the kernel (`zstd_compress.exe` from a Cycles build, or the `zstd` CLI) |

The HIP SDK install is the annoying part. AMD's installer wants to install the
whole stack, including a display driver; you do not want that, because the
project depends on the Adrenalin driver's HIP 5.7 runtime. On the test machine
the SDK installer was opened with 7-Zip and only the ROCm MSIs were installed:

- `ROCm_SDK_Core`
- `ROCm_Libs_Dev` / `ROCm_Libs_RT`
- `ROCm_RTC_Dev` / `ROCm_RTC_RT`

That leaves `C:\Program Files\AMD\ROCm\5.7` with clang 17 and `amdgcn/bitcode`,
and leaves the display driver alone.

For the STL, clone [microsoft/STL](https://github.com/microsoft/STL), check out
the `vs-2022-17.8` tag, and point `CYCLESRX_STL` at its `stl/inc` directory.
Only the headers are needed. Do not copy them into the repository; the build
looks for them by path.

## Build the shim

The generated forwarders are committed, so a normal build needs only MSVC:

```bat
cmd /c tools\cyclesrx\hip_shim\build_shim.bat
```

Output: `tools\cyclesrx\hip_shim\amdhip64_6.dll`.

The script finds `vcvars64.bat` in the usual Visual Studio 2022 locations. If
yours is elsewhere, set `CYCLESRX_VCVARS` to the full path before running it.

Regenerate the tables only if you change the hipew headers or the list of
locally implemented functions. It needs a Cycles 5.3 source tree:

```bat
python tools\cyclesrx\hip_shim\gen_shim.py --cycles C:\path\to\cycles
```

The script reads `third_party/hipew` from that tree and rewrites
`tools\cyclesrx\hip_shim\gen\`. The output is deterministic; a diff after
regeneration means the headers changed.

## Build the kernel

The kernel is compiled from the sources inside an installed Blender, not from a
Cycles checkout:

```bat
set CYCLESRX_HIP_SDK=C:\Program Files\AMD\ROCm\5.7
set CYCLESRX_STL=C:\src\STL\stl\inc

python tools\cyclesrx\build_kernel.py ^
  --blender "C:\Program Files (x86)\Steam\steamapps\common\Blender" ^
  --out build\tmp\kernel_gfx803.fatbin.zst
```

`--blender` accepts either the installation directory (the one with
`blender.exe`) or the `cycles/source` directory directly. `--zstd` points at a
specific compressor; otherwise the script looks at `CYCLESRX_ZSTD`,
`build\hip\bin\zstd_compress.exe` and `zstd` on `PATH`.

The build calls `tools\toolchain\hipcc\hipcc.py`, which is a wrapper around
`clang++.exe` from the HIP SDK. It removes `--genco` (upstream clang does not
have it), adds `--cuda-device-only`, and inserts the older STL. It also passes
`-amdgpu-early-inline-all=true` and `-amdgpu-function-calls=false`. Those two
flags are not optional: without them the module loads but every render is
black.

A kernel build takes about 3 minutes 20 seconds and produces a 5.3 MB clang
offload bundle, compressed to 1.5 MB. If the Blender version changes, rebuild —
the kernel ABI is version-specific.

## Assemble the kit

```bat
python tools\cyclesrx\package.py ^
  --shim tools\cyclesrx\hip_shim\amdhip64_6.dll ^
  --kernel build\tmp\kernel_gfx803.fatbin.zst
```

Output goes to `dist\CyclesRX`: the installer, the self-test, the retry
wrapper, `README.txt`, and `files\` with the shim and kernel. `package.py`
adds the UTF-8 BOM to the PowerShell files, which PowerShell 5.1 needs in order
to read non-ASCII text.

Zip `dist\CyclesRX` and that is the release.

## Testing

```bat
rem show what the installer would do
dist\CyclesRX\Install-CyclesRX.cmd -DryRun

rem install and allow more attempts for the test render
dist\CyclesRX\Install-CyclesRX.cmd -VerifyAttempts 8

rem crash statistics: N runs of the self-test through Blender
set CYCLESRX_BLENDER=C:\Program Files (x86)\Steam\steamapps\common\Blender
bash tools\cyclesrx\test_stability.sh 8

rem feature scene on the GPU, compared to a CPU render when one exists
bash tools\cyclesrx\verify_features_gpu.sh 6
```

`selftest.py` runs inside Blender and prints a single `CYCLESRX_RESULT:` line;
the installer keys off that. `verify_features.py` prints per-feature lines, a
timing line and an image comparison. `--cpu` renders the same scene on the CPU
for the reference.

To produce a CPU reference for the comparison:

```bat
"%CYCLESRX_BLENDER%\blender.exe" -b --factory-startup --python tools\cyclesrx\verify_features.py -- --cpu
```

## The patches

`patches/cycles-gfx803/` is for standalone Cycles builds and is not used by the
Blender kit. Apply against Cycles `v5.3.0`:

```bat
git -C C:\src\cycles apply C:\src\CyclesRX\patches\cycles-gfx803\*.patch
```

The patches keep every deviation behind a `CYCLESRX_*` environment variable or
a CMake option, so a build without them behaves like upstream. See
[patches/README.md](../patches/README.md) for what each one does.
