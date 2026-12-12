# Anatomy of Cycles 5.3: what exactly will have to be rewritten

Source: `source/cycles-in-blender-5.3.0/` (from the official `blender-5.3.0.tar.xz`),
cross-checked against `source/cycles-standalone-5.3.0/` (tag `v5.3.0` of the `blender/cycles` repository).

## 1. Size and composition

```
intern/cycles: 239 *.cpp  (104 770 lines)
               539 *.h    (113 650 lines)
                12 *.cu   (    390 lines)
total ~220 thousand lines of C++ (without third_party)
```

Top-level directories:

| Directory | Contents |
|---|---|
| `device/` | device abstraction, backends (cpu, cuda, hip, hiprt, metal, oneapi, optix, dummy, multi) |
| `kernel/` | kernel code: BVH traversal, shading, integrator; `kernel/device/<backend>` is the kernel entry point for a backend |
| `integrator/` | path tracing logic on the CPU side (task generation, `WorkTile`), shared by all devices |
| `bvh/` | BVH2 / Embree / OptiX / Metal BVH |
| `graph/` | shader graph, node system |
| `scene/` | scene, geometry, textures, cameras |
| `session/` | render session, buffers, denoising |
| `util/` | math, types (`types_float3.h` and similar), threads, MD5, paths |
| `app/` | standalone Cycles application (CLI/API) |
| `blender/` | the bridge into Blender (absent from the standalone repository) |
| `hydra/` | USD Hydra delegate |

## 2. Device abstraction

`device/device.h` is the base `Device` class with **52 virtual methods**. A backend has to
implement, in effect, four groups:

1. **Memory**: `mem_alloc`, `mem_alloc_sub_ptr`, `mem_free`, `mem_copy_to`, `mem_copy_from`,
   `mem_zero`, `mem_device_ptr`, `get_device_memory_info`, `init_host_memory`.
2. **Kernels**: `load_kernels(features)` loads and compiles all kernels; `release_kernels`.
3. **Execution queue**: `gpu_queue_create()` -> `DeviceQueue` (`device/queue.h`) with
   `enqueue(DeviceKernel, work_size, args)`; the kernel is picked by the `DeviceKernel` item.
4. **Optional**: `build_bvh`, `tex_alloc` (textures), `graphics_interop` (viewport display),
   `denoise` (OIDN runs on the CPU by default, GPU denoising is a separate story).

The `Device::create()` factory (`device/device.cpp`) is a `switch` over `DeviceType`; a new
backend means a new `case` plus a subdirectory in `device/` and `kernel/device/`.

## 3. Kernels: 50+ of them

`kernel/types.h`, the `DeviceKernel` enum: about 55 values, grouped like this:

- **Integrator**: `INTEGRATOR_INIT_FROM_CAMERA`, `INTERSECT_CLOSEST`, `INTERSECT_SHADOW`,
  `INTERSECT_SUBSURFACE`, `INTERSECT_VOLUME_STACK`, `INTERSECT_DEDICATED_LIGHT`,
  `INTERSECT_MNEE`, `SHADE_BACKGROUND`, `SHADE_SURFACE`, `SHADE_VOLUME`,
  `SHADE_SHADOW`, `SHADOW_PATH_MNEE_PENDING`, **`MEGAKERNEL`** …
- **Path management (split scheme)**: `QUEUED_PATHS_ARRAY`, `ACTIVE_PATHS_ARRAY`,
  `TERMINATED_PATHS_ARRAY`, `SORTED_PATHS_ARRAY`, `SORT_BUCKET_PASS`, `SORT_WRITE_PASS`,
  `COMPACT_PATHS_ARRAY`, `COMPACT_STATES`, `RESET`, `SHADOW_CATCHER_COUNT_POSSIBLE_SPLITS`.
- **Shaders/utilities**: `SHADER_EVAL_DISPLACE`, `SHADER_EVAL_BACKGROUND`,
  `SHADER_EVAL_CURVE_SHADOW_TRANSPARENCY`, `SHADER_EVAL_VOLUME_DENSITY`.
- **Film/post**: `FILM_CONVERT_*` (many variants for different pixel formats),
  `ADAPTIVE_SAMPLING_*`, `FILTER_*`, `CRYPTOMATTE_POSTPROCESS`, `PREFIX_SUM`.

Important: **current GPU backends in Cycles already run the split scheme** (separate
`INTERSECT_*`, `SHADE_*` kernels, path sorting and compaction), plus an optional megakernel.
Architecturally that is the same idea as the OpenCL split kernel from 2.93, only
implemented in C++/HIP/CUDA/Metal instead of OpenCL C.

## 4. How the HIP backend is built (our closest reference)

```
device/hip/            ~2 275 lines
  device_impl.cpp/.h   - Device implementation: memory, textures, kernel loading
  queue.cpp/.h         - hipStream, hipModuleLaunchKernel, block configuration
  kernel.cpp/.h        - hipModuleGetFunction by name "kernel_gpu_<name>"
  util.cpp/.h          - support gates, architecture name (gcnArchName)
  graphics_interop.cpp - viewport display through GL/D3D interop
kernel/device/hip/
  kernel.cpp           - entry point: includes kernel/device/gpu/* and all kernels
  compat.h             - ccl_device macros, types, GPU semantics
  config.h             - ccl_gpu_kernel(block, regs) -> __launch_bounds__ and block sizes
  globals.h            - KernelGlobals
```

Kernel build (`kernel/device/hip/CMakeLists.txt`):

```
hipcc --offload-arch=<arch> --genco kernel.cpp ... -o kernel_<arch>.fatbin
zstd -19 → kernel_<arch>.fatbin.zst → install/lib/
```

The architecture list is the CMake variable `CYCLES_HIP_BINARIES_ARCH`. Only the
architectures listed at build time make it into the package.

Loading (`device/hip/device_impl.cpp`, `compile_kernel`):

1. if a precompiled `lib/kernel_<arch>.fatbin.zst` exists, use it;
2. otherwise **JIT**: it looks for `hipcc` (`hipewCompilerPath`), builds the kernel into the cache
   `.../kernels/cycles_kernel_<arch>_<md5>` and loads it with `hipModuleLoadData`.
   JIT turns on with the environment variable **`CYCLES_HIP_ADAPTIVE_COMPILE=1`**
   (`util/debug.cpp:65`), otherwise on Windows, with precompiled kernels present,
   that path is closed.

Support gate (`device/hip/util.h`):

```cpp
static inline bool hipSupportsDevice(const int hipDevId)
{
  int major, minor;
  hipDeviceGetAttribute(&major, hipDeviceAttributeComputeCapabilityMajor, hipDevId);
  hipDeviceGetAttribute(&minor, hipDeviceAttributeComputeCapabilityMinor, hipDevId);
  return (major >= 10);   /* RDNA1 and newer; gfx803 = 8.0 → reject */
}
```

Plus `hipSupportsDeviceOIDN()`: a whitelist of gfx1030/gfx11xx/gfx12xx for GPU denoising
(we do not need it, OIDN can run on the CPU).

## 5. What this means for the port

Minimal diff to bring the HIP backend to life on gfx803:

| Location | Change |
|---|---|
| `device/hip/util.h` | `hipSupportsDevice`: allow `major == 8 && minor == 0` (or an env override) |
| `device/hip/device_impl.cpp` | do not take the "binary kernel not found" branch, allow JIT for gfx803 |
| `kernel/device/hip/CMakeLists.txt` | add `gfx803` to `CYCLES_HIP_BINARIES_ARCH` |
| build | our own `hipcc`/clang on LLVM ≤ 17 plus device-libs built for gfx803 |

The kernel code (220 thousand lines) stays **untouched**. That is the main argument
for the HIP path over the OpenCL path.

Constraints to accept:

- `WITH_HIPRT=OFF`: Polaris has no hardware RT, so rays go through BVH2.
- `WITH_CYCLES_DEVICE_ONEAPI`, `OPTIX`, `METAL` are off.
- GPU denoising (OIDN on HIP) does not work; CPU denoising is the normal Cycles mode, so this
  is not a problem.
- Viewport interop (GL/D3D) is a secondary task; headless render first.
