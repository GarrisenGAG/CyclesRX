# Building on Windows

> Status: **instructions, not yet run end to end**. The only parts checked are the ones marked
> "verified": MSVC, CMake, Ninja, compiling the probes. A full Cycles build needs
> the precompiled Blender libraries downloaded (~1.5-2 GB), and that is the first step of P2.

## 1. What is already in the project

| Tool | Path | Status |
|---|---|---|
| CMake 4.5.1 | `tools/toolchain/cmake-4.5.1-windows-x86_64/bin/cmake.exe` | verified |
| Ninja 1.13.2 | `tools/toolchain/ninja/ninja.exe` | verified |
| LLVM/Clang 17.0.6 | `tools/toolchain/llvm17/bin/clang++.exe` | verified (`clang version 17.0.6`) |
| MSVC 14.52.37025 | `D:\VisualStudio\VC\Auxiliary\Build\vcvars64.bat` | verified |
| Windows SDK | `10.0.26100.0` | verified |
| HIP headers 5.7 | `tools/third_party/hip-src/include` (+`amd_detail` from clr 5.7.1) | verified |
| OpenCL headers | `tools/third_party/opencl-headers` | verified |
| git-lfs | 3.8.1, in PATH | verified |

## 2. Build environment (bash → cmd)

The terminal here is git-bash. `vcvars64.bat` is a cmd script, so all builds go through

```bash
MSYS2_ARG_CONV_EXCL='*' cmd.exe /c "C:\path\to\build.bat"
```

A bat file template (see the working example `tools/probe/build_probes.bat`):

```bat
@echo off
call "D:\VisualStudio\VC\Auxiliary\Build\vcvars64.bat" >nul
set PATH=C:\Users\gxcea\Projects\Clang\CyclesRx\tools\toolchain\cmake-4.5.1-windows-x86_64\bin;%PATH%
set PATH=C:\Users\gxcea\Projects\Clang\CyclesRx\tools\toolchain\ninja;%PATH%
cd /d "%~dp0"
...
```

## 3. Cycles standalone

Important: in the downloaded tarball `lib/` holds empty directories (the libraries sit in git-lfs
and never make it into the archive). So either clone the repository, or add `lib` as a submodule
in our unpacked copy.

```bash
# option 1: clone (recommended for building)
git clone --branch v5.3.0 https://projects.blender.org/blender/cycles.git ~/Projects/Clang/CyclesRx/build/cycles-src
cd ~/Projects/Clang/CyclesRx/build/cycles-src
python src/cmake/make_update.py          # downloads lib/windows_x64 (git-lfs)

# configuration
cmake -B build -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DWITH_CYCLES_DEVICE_CUDA=OFF \
  -DWITH_CYCLES_DEVICE_OPTIX=OFF \
  -DWITH_CYCLES_DEVICE_HIP=ON \
  -DWITH_CYCLES_DEVICE_ONEAPI=OFF \
  -DWITH_CYCLES_DEVICE_METAL=OFF \
  -DWITH_CYCLES_HIP_BINARIES=OFF \
  -DWITH_CYCLES_OSL=OFF \
  -DWITH_CYCLES_EMBREE=OFF
cmake --build build -j 8
```

`WITH_CYCLES_HIP_BINARIES=OFF` matters at this stage: we do not try to build fatbins with every
`hipcc`, we turn JIT on instead (`CYCLES_HIP_ADAPTIVE_COMPILE=1`), and JIT does not care which
compiler we have, it finds `hipcc` in `HIP_PATH`.

Running it:

```bash
CYCLES_HIP_ADAPTIVE_COMPILE=1 HIP_PATH=C:/path/to/hip \
  ./build/bin/cycles.exe --device HIP --samples 32 --output out.png scene.xml
```

(Check the `cycles` flags against `cycles --help`: standalone has its own set.)

## 4. Blender 5.3 with our Cycles

```bash
git clone --branch v5.3.0 https://projects.blender.org/blender/blender.git build/blender-src
cd build/blender-src
python build_files/utils/make_update.py
make update
make -j 8            # or cmake -B build && cmake --build build
```

On Windows `make` is the GNUmakefile from the repository (it needs bash), and it calls cmake
itself. The built Cycles plugs into Blender like any other library; we edit our patches in
`build/blender-src/intern/cycles`, then run `cmake --build build --target cycles`.

## 5. OpenCL ICD (needed for the Blender 2.93 baseline)

On this machine `amdocl64.dll` sits in the DriverStore but is **not registered** as an ICD, so
OpenCL apps cannot see the GPU. Two ways:

1. Reinstall the AMD driver with the full package (not "Driver Only"): that gives you
   `C:\Windows\System32\amdocl64.dll` and the registry key.
2. Register it by hand (admin rights):

```bat
copy "C:\Windows\System32\DriverStore\FileRepository\amdocl.inf_amd64_5fda89f051c7bb83\amdocl64.dll" C:\Windows\System32\
reg add "HKLM\SOFTWARE\Khronos\OpenCL\Vendors" /v "C:\Windows\System32\amdocl64.dll" /t REG_DWORD /d 0 /f
```

Then check: `tools/probe/probe_opencl.exe` should find the platform without being told the DLL
path.

## 6. Known gotchas

- **MSYS paths**: native programs (cl.exe, cmake, ninja) do not understand `/c/...`, hand them
  `C:/...` instead.
- **`cmd //c`** in git-bash sometimes opens an interactive cmd; the reliable form is
  `MSYS2_ARG_CONV_EXCL='*' cmd.exe /c "C:\abs\path\script.bat"`.
- **vcvars64** is needed every time in a new cmd process; in a bat file, put it on the first line.
- **git-lfs** is required: without it `lib/` stays empty and CMake fails when looking for TBB.
- **Python without pip**: the system Python 3.14.9 has no pip; Blender scripts use their own
  bundled Python, so the stdlib is enough for `make update`.

## 7. gfx803 toolchain (verified 2026-12-01)

The setup that actually builds Cycles kernels for Polaris on this machine:

```
HIP SDK 5.7.1 (clang 17, device-libs)      C:\Program Files\AMD\ROCm\5.7
        +
STL from VS 17.8 (works around error STL1000)  tools/third_party/msvc-stl-1438/stl/inc
        +
hipcc wrapper (--genco → clang -c)         tools/toolchain/hipcc/bin/hipcc (+ hipcc.py)
        ↓
clang++ -x hip --offload-arch=gfx803 --rocm-path=... --cuda-device-only -O2 -isystem <oldstl> -c
        ↓
clang offload bundle (the driver's amdhip64.dll accepts it)
```

Installing the SDK without the driver (so the working Adrenalin install does not break):

```bat
rem 1) unpack the installer with 7-Zip
7zr.exe x hip-sdk-5.7.1.exe -ohip-sdk-extract "Packages\Apps\ROCmSDKPackages\SDKCore\ROCm_SDK_Core.msi" ^
  "Packages\Apps\ROCmSDKPackages\LibrariesDevelopment\ROCm_Libs_Dev.msi" ^
  "Packages\Apps\ROCmSDKPackages\LibrariesRuntime\ROCm_Libs_RT.msi" ^
  "Packages\Apps\ROCmSDKPackages\RTCDevelopment\ROCm_RTC_Dev.msi" ^
  "Packages\Apps\ROCmSDKPackages\RTCRuntime\ROCm_RTC_RT.msi"

rem 2) install only these (no Packages\Drivers\Display)
msiexec /i SDKCore\ROCm_SDK_Core.msi /qn /norestart
msiexec /i LibrariesDevelopment\ROCm_Libs_Dev.msi /qn /norestart
...
```

Checking that the setup still works (≈3.5 minutes):

```bash
python tools/toolchain/hipcc/hipcc.py --offload-arch=gfx803 --genco \
  source/cycles-in-blender-5.3.0/kernel/device/hip/kernel.cpp -o build/tmp/k.hsaco
tools/exp-gfx803/host_hip_module.exe build/tmp/k.hsaco kernel_gpu_integrator_intersect_closest
# → hipModuleLoadData -> hipSuccess, hipModuleGetFunction -> hipSuccess
```

Variables that `work/env.bat` sets:

| Variable | Value | Purpose |
|---|---|---|
| `HIP_ROOT_DIR` | `C:\Program Files\AMD\ROCm\5.7` | CMake looks for HIP |
| `HIP_ROCCLR_HOME` | `...\tools\toolchain\hipcc` | hipew looks for `bin\hipcc` |
| `CYCLES_HIP_ADAPTIVE_COMPILE` | `1` | JIT instead of a precompiled fatbin |
| `CYCLESRX_GFX8` | `1` | lifts the "cc >= 10" gate in patched Cycles |
