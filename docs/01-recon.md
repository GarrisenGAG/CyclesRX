# Recon: what is actually on this machine

Data captured on 1 December 2026. All numbers below come from our own probes in
`tools/probe/`, not from a retelling of the documentation.

## 1. Hardware and driver

| Parameter | Value |
|---|---|
| GPU | **AMD Radeon RX 580 2048SP** (Polaris 20, `Ellesmere`, gfx803) |
| VRAM | 8192 MiB (max single alloc 6745 MiB) |
| CU / clock | 32 CU / 1284 MHz (in OpenCL devices) |
| Driver | 31.0.21925.1001 (date 2026-05-20) |
| OS | Windows 11 Pro build 26200 |

Note: "2048SP" is the Chinese OEM version of the RX 580 with 32 CU (an RX 570 in effect).
One thing matters for us: **gfx803**, the last GCN generation AMD cut from
ROCm back in 4.5.

## 2. OpenCL stack (driver)

`clGetPlatformIDs` through `amdocl64.dll` from DriverStore:

```
platform name     : AMD Accelerated Parallel Processing
platform version  : OpenCL 2.1 AMD-APP (3584.0)
device name       : Ellesmere
device version    : OpenCL 2.0 AMD-APP (3584.0)
driver version    : 3584.0 (PAL,HSAIL)
opencl c          : OpenCL C 2.0
compute units     : 32
clock             : 1284 MHz
global mem        : 8192 MiB
local mem         : 32 KiB (on-chip)
max work-group    : 256
fp64              : yes, FMA
SVM               : coarse + fine-buffer
on-device queues  : yes
IL (SPIR-V)       : no
cl_khr_subgroups  : yes
cl_khr_fp16       : yes
cl_khr_mipmap_image, cl_khr_3d_image_writes, cl_khr_depth_images : yes
cl_amd_media_ops, cl_amd_vec3, cl_amd_printf, cl_amd_device_attribute_query : yes
```

**Key findings:**

1. The kernel compiler works and targets gfx803 right now:
   ```
   build ok in 51 ms
   0.512 ms/kernel  ->  1048.7 GFLOP/s (fp32, fma)
   ```
   So 32 Polaris CU give ~1 TFLOP/s fp32 on a plain FMA loop, the order of magnitude
   expected for an RX 580 (peak ~6.2 TFLOP/s; we measured a deliberately unoptimized kernel).
2. `cl_khr_subgroups` and `cl_khr_fp16` are present, and these are exactly the extensions the
   Cycles OpenCL backend lacked in 2012-2016. So the entry bar for the OpenCL path is lower than back then.
3. **No SPIR-V.** So kernels have to be compiled from OpenCL C by the driver
   compiler (slow, seconds to minutes for a big kernel), cached as binaries and
   shipped in the package.
4. **No ICD registration**: the `HKLM\SOFTWARE\Khronos\OpenCL\Vendors` key is not in the registry,
   `amdocl64.dll` sits only in `DriverStore` and is not copied to `System32`. So
   *ordinary* applications (Blender 2.93 included) will not see the GPU through OpenCL until the ICD is
   registered. We load the DLL directly by path from DriverStore.
   To run in the normal mode, either reinstall the driver with the OpenCL component
   or add the registry key (admin rights needed). See `docs/06-build-windows.md`.

## 3. HIP stack (driver)

`C:\Windows\System32\amdhip64.dll` holds a full HIP runtime:

```
FileVersion : 10.0.3584.0
ProductName : amdhip64 5.7 AMD-APP.dbg (3584.0)
hipRuntimeGetVersion -> 50731541   (5.7.31541)
hipGetDeviceCount    -> hipSuccess (1)
device 0 name        -> AMD Radeon RX 580 2048SP
total mem            -> 8.00 GiB
hipGetDeviceProperties -> hipSuccess
```

**Key finding:** driver HIP 5.7 **sees** the RX 580 and exposes it as a normal device.
Officially "HIP on Windows does not support Polaris", but in practice the agent is created.
Open question: will the runtime accept a *code object* built for gfx803. That is
the decisive experiment in `tools/exp-gfx803/` (see `docs/04-strategy.md`).

The full HIP SDK (with `hipcc`, `clang`, `rocm-device-libs`) is **not installed** on the machine:
there is no `C:\Program Files\AMD\ROCm` directory, and `hipcc`/`rocminfo` are not found. So
`amdhip64.dll` came with the driver, not with the SDK.

## 4. Build tools

| Component | Status |
|---|---|
| MSVC 14.52.37025 (VS in `D:\VisualStudio`) | present |
| Windows SDK 10.0.26100.0 | present |
| CMake 4.5.1 | downloaded into `tools/toolchain/cmake-4.5.1-windows-x86_64` |
| Ninja 1.13.2 | downloaded into `tools/toolchain/ninja` |
| git 2.56.1 + git-lfs 3.8.1 | present |
| Python 3.14.9 | present (no pip) |
| LLVM/Clang 17.0.6 (for gfx803) | downloaded by the installer into `tools/toolchain/` |
| clang, cmake, ninja in PATH | no, we use local copies from `tools/toolchain` |

## 5. What this means for the project

- The hardware is alive and computes: ~1 TFLOP/s fp32 on a naive FMA kernel (deliberately not optimal;
  the real RX 580 ceiling per specs is ~6 TFLOP/s). We will learn the real Cycles speed
  only after the backend runs. The number is a reference point, not a forecast.
- Both candidate runtimes (OpenCL 2.0 and HIP 5.7) are on the machine and see the card.
- The upstream path is closed at the software level, not the hardware level: the `compute capability >= 10` gate in
  `device/hip/util.h`, no fatbin for gfx803, and no OpenCL backend in Cycles 5.3.
