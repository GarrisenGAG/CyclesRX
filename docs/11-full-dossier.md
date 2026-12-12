# Cycles on gfx803 (Polaris): full dossier: what works, what crashes, what has been verified

> Document for external review. Everything below comes from real runs on one
> machine, with commands and numbers. Goal: find the cause of, or a workaround for,
> the driver crashes (section 6) in a way that works **on this exact hardware**,
> without reinstalling the OS and without a second GPU.

**How to read this:** §1-2 cover what the system is and what already works; §5-6 are the core of the problem
(launch sequence, disassembler, write addresses); §7 lists every experiment carried out
with numbers and what each one ruled out; §8 covers the other gotchas (toolchain, Blender,
installer); §9 is what still needs checking; §10 is the constraints; §11 is the questions
that need answers; **§12 is the second round: minimal reproducer, VEH dump,
comparison with a mini kernel, and exact localization (read this first)**; §13 is the
artifact map. If time is short, read §12, §6.4 and §11.

---

## English abstract (for a quick read)

Goal: make Cycles (Blender 5.3, Steam build) render on an AMD RX 580 2048SP,
`gfx803` (Polaris), which AMD removed from ROCm ≥ 4.5 and LLVM ≥ 18.

Working: a 48 KB shim `amdhip64_6.dll` (125 exports = exactly what Blender's
hipew6 requires; 101 generated forwarders to the driver's HIP 5.7 runtime, 24
local implementations for `hipGetDevicePropertiesR0600`, attribute/version
spoofing, and HIP5↔HIP6 struct/enum translation) plus a precompiled
`kernel_gfx803.fatbin.zst` built with clang 17 from the sources Blender ships.
Result: the GPU device appears in Cycles, F12 renders, viewport renders, and a
12-feature test scene matches CPU (max diff 0.0196 ≈ 5/255, 0.02 % pixels).

Hard blocker (now fixed, see §12.8): **≈56 % of processes crashed** with an access violation *inside*
`amdhip64.dll` (HIP 5.7) at a **fixed** offset `+0x3a8d72`, always on the **same
launch**: the first `kernel_gpu_prefix_sum` (launch #7 of the identical
sequence, grid=(1,1,1), block=(1024,1,1), shared=0), from
`PathTraceWorkGPU::compute_sorted_queued_paths`. In successful runs the very
same launch passes. Faulting instruction is a `lock xadd [rcx+8]` reference-count
increment on a bogus `std::shared_ptr`-like object; the written address is always
`0x<heap-hi32>00000000 + 8` (low 32 bits of the pointer are zero).

Ruled out (measured, n≥8 each, see §7): single stream, launch serialization,
sync-after-every-launch, sync copies, no host-mapped memory, runtime warm-up,
`hipDeviceLmemResizeToMax` removal, single-thread render, raw ELF vs clang
bundle, legacy `hipExtModuleLaunchKernel`/`hipHccModuleLaunchKernel`, kernel
metadata warm-up. No GPU watchdog/TDR dumps are produced today (they exist only
from an unrelated earlier session). The same offset was observed in a standalone
Cycles build with the *native* HIP 5 API (no shim), so this is not caused by the
shim's struct translation.

Round 2 (see §12) turned this into a precise instrument: a 60-line C reproducer
(`tools/cyclesrx/repro/`, 1.5 s per process) loads the same gfx803 code object and
launches one kernel. Results: `hipModuleLoadData`, `hipModuleGetFunction` and
`hipStreamSynchronize` are **always** fine (12/12), only the **launch** fails
(1/12). Every kernel that takes `global_buffer` (device pointer) arguments fails
8/8 (`shade_surface`, `init_from_camera`, `intersect_closest`,
`queued_paths_array`, `shade_background`), while `integrator_reset`, whose only
argument is `by_value`, survives 8/8. A VEH dump (RtlVirtualUnwind) shows the
driver's argument-teardown loop at `amdhip64+0x3BED70` calling
`release()` (`+0x3A8D72`) on an array entry equal to the real object pointer
`0x1E4E50A3100` **with its low dword zeroed** (`0x1E400000000`). `extra` is not
supported by this driver at all (`hipErrorInvalidValue` for 20/24/32/280 bytes;
an earlier "12/12" reading was a false positive because the launch return code
was not checked). Metadata parsed from the code object: all 78 Cycles kernels
carry COV5 hidden args, `kernarg_segment_size` 264..400; a minimal 3-arg kernel
built with the same clang has kernarg 20 and **no** hidden args and never crashes
(8/8), while the *same* 5-line kernel, forced to call `__ockl_get_local_size()`
(which makes clang emit the same 15 hidden args, kernarg 280), crashes 7/8. The
trigger is therefore the presence of COV5 hidden args in the code object, not
Cycles, not module size, not the argument types. Alternate runtimes are a dead
end: `amdhip64_7.dll` from rocm_sdk_core 7.2 crashes inside `DllMain`, and the
2023 build of `amdhip64.dll` bundled in the HIP SDK 5.7.1 installer crashes during
init; only the runtime shipped with the installed KMD works, and Polaris cannot
get a newer driver. Remaining options: a COV4 code object (needs a patched `hip.bc`
module flag) or an AMD bug report, for which an 8 KB reproducer now exists.

---

## 1. Hardware and software (exact)

| Item | Value |
|---|---|
| GPU | AMD Radeon RX 580 2048SP, **gfx803** (Polaris 20), 4 GB, the only card in the system, it also drives the display |
| CPU | Intel Xeon E5-2650 v2, 8 cores / 8 threads |
| RAM | 31.9 GB |
| OS | Windows 11 Pro, build **26200**, 10.0.26200 |
| AMD driver | 31.0.21925.1001 (Adrenalin), `amdhip64.dll` **10.0.3584.0**, 19 435 536 B, md5 `60838d28c30b1204d5bc57230f90b317` |
| HIP runtime | version **50731541** (HIP 5.7), at `C:\Windows\System32\amdhip64.dll`; no other copy on disk (DriverStore holds the same file) |
| Blender | **5.3.0**, hash `02f0899d78e3`, Steam build: `C:\Program Files (x86)\Steam\steamapps\common\Blender` |
| Kernel compiler | clang 17.0.6 from HIP SDK 5.7.1 (`C:\Program Files\AMD\ROCm\5.7`), ROCm components only, no driver; STL from VS 17.8 |
| Shim build | MSVC (`D:\VisualStudio`), x64 |
| TDR | `TdrDelay=8`, `TdrLevel=3` (`HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers`) |

Important: there is **no second GPU**, so "move the display output to another
card" is not available as an experiment. Reinstalling the OS is not acceptable.

---

## 2. What already works (verified by runs)

Blender is **not rebuilt** and `blender.exe` is **not patched**. Two files are added:

```
<Blender>\amdhip64_6.dll                                              (48-52 KB, the shim)
<Blender>\5.3\scripts\addons_core\cycles\lib\kernel_gfx803.fatbin.zst (1.53 MB, the kernel)
<Blender>\.cyclesrx\manifest.json                                     (what was added, backups)
```

Verified:

| Check | Result |
|---|---|
| device in Cycles | `AMD Radeon RX 580 2048SP` appears as **HIP** and can be enabled |
| F12 / `blender -b` | renders; the 12-feature scene completes end to end |
| viewport | `Rendered` renders on the GPU (**1288 kernel launches** in an 18-second GUI session) |
| compositor, OIDN denoise (CPU), passes, motion blur, hair, point cloud, volume, subdivision, shadow catcher, light tree, image textures | all ✅ in one scene |
| accuracy vs CPU | 320×200×32 spp: **max 0.0196 (≈5/255), mean 1.8·10⁻⁵, 0.02 % of pixels above threshold** |
| speed | same scene: GPU **4.64 s**, CPU 7.97 s (1.7×); 64×64×4 spp: GPU 1.95 s (spread 1.95-48 s because of the driver), CPU 4.90 s |
| installer | finds Blender (Steam VDF/registry/typical paths), installs, verifies with a render, `-Revert` rolls back completely (after rollback the CPU render gives the same mean/peak, 19 foreign `kernel_gfx*.fatbin.zst` files intact) |

Kernel: built from `.../5.3/scripts/addons_core/cycles/source` (Blender ships the
kernel sources!), clang 17, flags `-x hip --offload-arch=gfx803 --cuda-device-only
-O2 … -D CCL_NAMESPACE_BEGIN= -D CCL_NAMESPACE_END= -D HIPCC -D WITH_NANOVDB`,
plus the mandatory `-mllvm -amdgpu-early-inline-all=true -mllvm
-amdgpu-function-calls=false`. Result: ELF 9 821 736 B, `.zst` 1 565 187 B,
**78 entry points** `kernel_gpu_*` (156 dynsym records). For comparison: the stock
`kernel_gfx1030.fatbin.zst` is 1 088 711 B.

---

## 3. How the `amdhip64_6.dll` shim is organized (the essentials, nothing extra)

Blender 5.3 is built against **hipew6**: it loads `amdhip64_6.dll`, requires **exactly 125**
functions and the symbol `hipGetDevicePropertiesR0600`. The driver's `amdhip64.dll` (HIP 5.7)
exports **124 of 125**; only `hipGetDevicePropertiesR0600` is missing.
A full compatibility layer is therefore not needed.

- **101 forwarders** generated from the `hipew.h` typedefs in C (not via `.def`: the
  MSVC linker from that toolchain refuses `name=amd64.name`, LNK2001).
  The compiler checks the signatures.
- **24 local functions**:
  - `hipGetDevicePropertiesR0600`: two `hipDeviceProp_t` layouts (HIP5 and HIP6)
    in separate TUs, exchanged through a neutral `rx_props`. Checked against the live driver:
    `gcnArchName` sits at offset **396** in the HIP5 layout;
  - `hipDeviceGetAttribute`: values come from the device properties (HIP 5.7 does
    not support some attributes and returns an error: `TotalGlobalMem`,
    `PciDomainID`), plus compute capability spoofed to **10.0** for `gfx80x`
    (otherwise the upstream gate `major >= 10` refuses Polaris);
  - `hipDriverGetVersion`: returns **60241512** (the real 50731541 goes to the log);
  - `hipDrvMemcpy2DUnaligned`, `hipMemcpyParam2D(Async)`, `hipDrvMemcpy3D(Async)`,
    `hipPointerGetAttributes`: **`hipMemoryType` translation** (HIP5: Host=0,
    Device=1, Array=2, Unified=3, Managed=4; HIP6: Unregistered=0, Host=1,
    Device=2, Managed=3, Array=10, Unified=11) and `HIP_MEMCPY3D`
    (`unsigned int` → `size_t`). Without it image textures crashed:
    `hipErrorInvalidValue` in `hipDrvMemcpy2DUnaligned`;
  - `hipStreamCreate*`, `hipStreamSynchronize`, `hipMemcpy*Async`,
    `hipMemset*Async`, `hipModuleLoadData`, `hipModuleGetFunction`,
    `hipModuleLaunchKernel`, `hipInit`, `hipCtxCreate`: compatibility mode and
    diagnostics (see §7).
- Compatibility mode by default: `hipStreamDefault` instead of non-blocking,
  synchronous copies instead of async, polling `hipStreamQuery` instead of
  `hipStreamSynchronize` (in the standalone port this gave a more stable render).

Shim environment variables: `CYCLESRX_HIP_COMPAT`, `_LOG` (0/1/2), `_SERIALIZE`,
`_SINGLE_STREAM`, `_NO_HOSTMAP`, `_CC_SPOOF`, `_WARMUP`, `_NO_LMEM_RESIZE`,
`_SYNC_LAUNCH`, `_WARM_KERNELS`, `_LAUNCH_API=ext|hcc`, `_RUNTIME=<path to dll>`.

---

## 4. How to reproduce it (commands)

```bat
:: shim
python tools\cyclesrx\hip_shim\gen_shim.py
cmd /c tools\cyclesrx\hip_shim\build_shim.bat

:: kernel from the sources of the installed Blender (~8 min)
python tools\cyclesrx\build_kernel.py --blender "C:\Program Files (x86)\Steam\steamapps\common\Blender" ^
       --out build\tmp\kernel_gfx803_elf.fatbin.zst

:: package and install
python tools\cyclesrx\package.py --kernel build\tmp\kernel_gfx803_elf.fatbin.zst
dist\CyclesRX\Install-CyclesRX.cmd            :: + -DryRun / -Revert

:: measurements
bash tools\cyclesrx\test_stability.sh 16      :: success rate per process
bash tools\cyclesrx\diag_crash_sites.sh 8     :: RIP offset, write address, last kernel
bash tools\cyclesrx\verify_features_gpu.sh 6  :: 12-feature scene + comparison with CPU
```

Self-test inside Blender: `tools/cyclesrx/selftest.py` (prints
`CYCLESRX_RESULT: OK|FAIL ...`). Diagnostics: `%TEMP%\cyclesrx-hip.log`,
`%TEMP%\blender.crash.txt`.

---

## 5. Where exactly it breaks: the sequence

Shim logs at `CYCLESRX_HIP_LOG=2` (full launch list) show an **identical**
sequence for the first seven launches in every run:

| # | kernel | grid | block | shared |
|---|---|---|---|---|
| 1 | `kernel_gpu_integrator_shade_surface` | (1,1,1) | (1024,1,1) | 0 |
| 2 | `kernel_gpu_integrator_reset` | (1024,1,1) | (1024,1,1) | 0 |
| 3 | `kernel_gpu_integrator_init_from_camera` | (63,1,1) | (1024,1,1) | 0 |
| 4 | `kernel_gpu_integrator_intersect_closest` | (63,1,1) | (1024,1,1) | 0 |
| 5 | `kernel_gpu_integrator_queued_paths_array` | (63,1,1) | (1024,1,1) | 4100 |
| 6 | `kernel_gpu_integrator_shade_background` | (53,1,1) | (1024,1,1) | 0 |
| **7** | **`kernel_gpu_prefix_sum`** | **(1,1,1)** | **(1024,1,1)** | **0** |

- In a **successful** run the same seventh row passes, and 34 more launches
  follow (41 in total), `prefix_sum` appears **3 times** and all three succeed.
- In a **failing** run the crash happens **inside the seventh launch**
  (`prefix_sum`); in the 12 recorded crashes the position is the same, the
  grid/block/shared values are the same.

### 5.1 Refinement (warm-up experiment, `CYCLESRX_HIP_WARM_PREFIX=1`)

Since `prefix_sum` is the seventh launch, the hypothesis was that state left
behind by the first six was to blame. The warm-up moves the `prefix_sum` launch
to `hipModuleGetFunction`, that is, before all other launches. Result:

| Mode | n | Successes | What the log shows |
|---|---|---|---|
| no warm-up | 54 | 30 (56 %) | crash on launch 7, name `prefix_sum` |
| with warm-up | 12 | 3 (25 %) | crashes **at 0 launches**: the process dies inside the warm-up, before the first real launch |
| with warm-up + `LOG=2` | 6 | 1 | 5 crashes, all with "launches before crash = 0", `RIP+0x3a8d72` |

Consequences to accept as fact:

1. State left over from the first six launches is **not** the cause, and neither is the
   queue/stream: the crash reproduces in a clean process right after module load.
2. The trigger is **the launch of this function itself**: moving it elsewhere in
   time changes nothing, the risk moves with the launch.
3. The risk is about one per process: in successful processes `prefix_sum` then
   runs 2 more times and both pass. That makes "first launch of the function in a
   process" the decision point (this looks like lazy initialization of
   per-function driver state where the losing thread works with an already freed
   object; see §6.3, this is exactly `++refcount` on a `shared_ptr`).
4. Why this particular function was chosen is an open question (§11, question 2).

Call site (Blender stack, `tools/cyclesrx/selftest.py`, 320×200, 16 spp):

```
amdhip64.dll        hipMemUnmap            (Blender's symbolization: wrong, this is mid-function)
amdhip64.dll        hipPeekAtLastError     (same)
amdhip64.dll        hipModuleLaunchKernelExt
amdhip64.dll        hipModuleLaunchKernel
amdhip64_6.dll      hipModuleLaunchKernel  ← our shim
blender.exe         ccl::HIPDeviceQueue::enqueue
blender.exe         ccl::PathTraceWorkGPU::compute_sorted_queued_paths
blender.exe         ccl::PathTraceWorkGPU::enqueue_path_iteration
blender.exe         ccl::PathTraceWorkGPU::render_samples
tbb12.dll           tbb::detail::d1::start_for<…>
blender.exe         ccl::PathTrace::render_pipeline
blender.exe         ccl::Session::render_samples
```

In Cycles 5.3 this spot looks like this (`src/integrator/path_trace_work_gpu.cpp`):

```cpp
int sort_buckets = device_scene_->data.max_shaders * num_sort_partitions_;
const DeviceKernelArguments args(&d_counter, &d_prefix_sum, &sort_buckets);
queue_->enqueue(DEVICE_KERNEL_PREFIX_SUM, work_size, args);
```

Kernel signature (`src/kernel/device/gpu/kernel.h:673`):

```cpp
kernel_gpu_prefix_sum(ccl_global int *counter, ccl_global int *prefix_sum,
                      const int num_values)
{ gpu_parallel_prefix_sum(ccl_gpu_global_id_x(), counter, prefix_sum, num_values); }
```

The arguments are therefore two device pointers (8+8) and an int, 20 B of kernarg
in total. `prefix_sum` is the only launch in this sequence with a **small
kernarg and a single block of 1024 threads**.

---

## 6. Crash forensics (the main part)

### 6.1 The exact block from the Blender log

```
Error   : EXCEPTION_ACCESS_VIOLATION
Address : 0x00007FFC13018D72
Module  : amdhip64.dll
Thread  : 00004164
```

In another run: `Address : 0x00007FFC2A568D72`, `Module : amdhip64.dll`,
`Parameters[0] (action) : 0x0000000000000001 (write)`,
`Parameters[1] (address) : 0x000001D700000008`.

### 6.2 The offset is fixed

The module base is taken from the shim log (`init: amdhip64.dll=0x…`), and for
every crash it comes out to exactly **`+0x3a8d72`** (DLL ImageBase `0x180000000` → VA
`0x1803a8d72`). No spread.

### 6.3 Disassembly at the crash site (correction: this is `release()`, not `retain()`)

`llvm-objdump -d --start-address=0x1803a8d60 --stop-address=0x1803a8db8 amdhip64.dll`:

```asm
1803a8d6a:  movq   %rcx, %rbx
1803a8d6d:  movl   $0xffffffff, %edi        ; -1
1803a8d72:  lock
1803a8d73:  xaddl  %edi, 0x8(%rcx)          ; <-- THE WRITE: refcount += (-1)
1803a8d77:  subl   $0x1, %edi               ; was 1 -> now 0 ?
1803a8d7a:  jne    0x1803a8d92              ;   no: leave
1803a8d7c:  movq   (%rcx), %rdx             ;   yes: take the vptr
1803a8d7f:  callq  *0x8(%rdx)               ;   and call the destructor (vtable+8)
1803a8d92:  movq   0x30(%rsp), %rbx
1803a8d97:  movl   %edi, %eax
1803a8d99:  addq   $0x20, %rsp
1803a8d9d:  popq   %rdi
1803a8d9e:  retq
```

This reads unambiguously as **`release()`**: it decrements the object's reference
count and, if the count has hit zero, calls the virtual destructor. `retain()` is
the neighbouring function at `+0x3a8da0` (`movl $0x1` / `lock xaddl` / `incl`), and it
plays no part here.

Important consequence for the diagnosis: **the object is not corrupted, the pointer
to it is**; `rcx = 0x<hi32>00000000`, so the write to `[rcx+8]` lands in a page
that does not exist. Somebody calls `release()` (or destroys an object that owns it)
through a pointer whose **low dword is zeroed**. An atomic 8-byte write cannot
produce that; it is either a 4-byte write of zero into the low half of the
pointer slot, or a field read at a wrong offset.

### 6.4 Write address: always "half a pointer"

Every write address from the crashes, collected:

```
0x1D700000008  0x29A00000008  0x1C600000008  0x1F100000008  0x19A00000008
0x21400000008  0x1C700000008  0x17200000008  0x2A500000008  0x1E500000008
0x20600000008  0x25200000008  0x25500000008  0x26700000008  0x17C00000008
0x1B500000008  0x15500000008  0x1EF00000008  0x19A00000008  0x1D700000008
```

In every case: **the upper 32 bits are a real heap address of the process** (in the
same processes threads and buffers lived in `0x155…0x2A5…`), the **low 32 bits are
zeros**, and 8 (the counter offset) is added on top. This is the signature of a
**partially written 64-bit pointer** (or a pointer with its low dword zeroed), not
of random garbage.

### 6.5 What is ruled out at the level of "the GPU hung"

- The ~40 crashes so far **left not one** live kernel dump.
- `C:\Windows\LiveKernelReports\` contains `AMD_WATCHDOG` (1 MB) and `WATCHDOG`
  (0.43-1.07 MB) plus one full 7.6 GB dump, and all of them are from **4 December**
  17:06-19:49 (the era of the heavy volume experiments), not from 6 December.
- The System event log has **no** 4101/4102/141 events (display reset/stop) at all.
- The Vulkan/OpenCL stack on this machine works (the OpenCL kernel ran stably,
  1048.7 GFLOP/s fp32), so the GPU and the driver's ordinary paths are alive.

Conclusion: the current AV is a **host-side bug in the driver runtime**, not TDR/hang.

### 6.6 It is not our shim

The same offset `amdhip64+0x3a8d72` was observed in a **standalone Cycles 5.3 build**
(`build/hip/bin/cycles.exe`) built against hipew5 (native HIP 5 API, no struct
translation, with a sync-copy patch). The bug reproduces on the native API, so it
is not a consequence of our translation.

### 6.7 It does not depend on the scene or the device

Reproduces on the default Blender scene (cube+light+camera) and on a complex
12-feature scene; at 320×200×16 spp, at 64×64×4 spp; with 4 GB VRAM and 31.9 GB RAM.
In other words, it is neither memory pressure nor a particular shader.

---

## 7. Every stability experiment carried out so far

The baseline accumulated across all runs: **30/54 ≈ 56 %** successful processes.
Each "run" is a separate `blender -b --factory-startup --python
selftest.py` process (320×200, 16 spp, denoise, compositor); success = `CYCLESRX_RESULT: OK`.

| Configuration | n | Successes | % | Verdict |
|---|---|---|---|---|
| baseline (compat mode: sync copies, default stream, polling) | 54 | 30 | 56 % | reference |
| `hipStreamNonBlocking` → `hipStreamDefault` (already in the baseline) | - | - | - | kept |
| one shared stream for all queues (`_SINGLE_STREAM=1`) | 8 | 3 | 38 % | worse, within noise |
| launch serialization by mutex (`_SERIALIZE=1`) | 8 | 4 | 50 % | no effect |
| synchronization **after every** launch (`_SYNC_LAUNCH=1`) | 8 | 2 | 25 % | **the "arguments on the stack" hypothesis is closed** |
| no host-mapped memory (`_NO_HOSTMAP=1`) | 8 | 6 | 75 % | noise (SE ≈ 17 pp) |
| no host-mapped + one stream | 8 | 5 | 62 % | noise |
| no `hipDeviceLmemResizeToMax` (`_NO_LMEM_RESIZE=1`) | 8 | 4 | 50 % | no effect |
| runtime warm-up of malloc/memset/sync in `hipInit` (`_WARMUP=1`) | 8 | 5 | 62 % | noise |
| single-threaded Blender render (`-t 1`) | 8 | 3 | 38 % | worse, noise |
| kernel as raw ELF instead of clang bundle | 8 | 4 | 50 % | no effect |
| `hipExtModuleLaunchKernel` (`_LAUNCH_API=ext`) | 24 | 15 | 62 % | **closed**: +6 pp at SE ≈ 12; frame is slower (5-7 s vs 3-4) |
| `hipHccModuleLaunchKernel` (`_LAUNCH_API=hcc`) | 8 | 3 | 38 % | worse, noise |
| function metadata warm-up `hipFuncGetAttribute`+occupancy (`_WARM_KERNELS=1`) | 12 | 5 | 42 % | **closed** |
| `prefix_sum` warm-up at load (`_WARM_PREFIX=1`, `n=0`) | 12 | 3 | 25 % | **closed**: the crash moved to load time (see §5.1), the trigger is the launch itself |

What this **rules out**:

1. Number/type of streams and queue concurrency.
2. Race in completion handling (`hipStreamSynchronize` vs polling); both were tested.
3. Synchronous vs asynchronous copies, host-mapped/pinned memory.
4. Lazy initialization of context/device (warm-up) and the LDS reserve.
5. Lifetime of `kernelParams` (the `enqueue()` stack).
6. Launch branch (`hipModuleLaunchKernel` / `…Ext` / legacy `hipExt…` / `hipHcc…`).
7. Code object format (bundle vs ELF) and the number of Blender threads.
8. Lazy initialization of per-function metadata.
9. State left by the first six launches, and binding to a queue/stream
   (the warm-up moves the crash to load time, §5.1).

The main thing that is **not** ruled out and deserves attention: the crash is caused by
**the launch of `kernel_gpu_prefix_sum` itself**, and specifically the first one in the
process. Everything else (scene, frame size, samples, volumes) has no effect.

What has **not** been checked yet: another runtime (HIP 6.x/7.x), minidumps + stack
resolution, a kernel built with `-O1` / a different code object version, VRAM
stress, TdrDelay, a "clean boot" of the OS, a second card (there is none).

Statistics: at 56 % and n = 8 the confidence interval is ±35 pp. Telling 56 %
from 75 % needs ≥ 24-30 runs per arm; catching 56 % against 40 % needs on the
order of 130. The single 6/8 series that looked like a find dissolved into
62 % against 56 % at n = 24.

---

## 8. Other project problems (not about stability, but worth knowing)

### 8.1 The gfx803 toolchain
- **LLVM ≥ 18 dropped gfx803** → clang **17** from HIP SDK 5.7.x is required.
- **MSVC STL newer than ~14.4x does not compile with clang 17** (`error STL1000`) → the STL
  from VS 2022 17.8 is supplied through `-isystem`.
- `--genco` is a ROCm patch that the Windows clang build does not have → we build with `-c`,
  the driver accepts the clang bundle (and raw ELF as well).
- `ld.lld -shared` is unusable: `hipModuleLoadData` → `hipErrorSharedObjectInitFailed`.
- **Without `-amdgpu-early-inline-all`** the driver loads the module but produces a **black frame**.
- `GPU_KERNEL_BLOCK_NUM_THREADS`/`MAX_REGISTERS` cannot be changed (1024/64 work,
  256/128 → `Launch failed`).
- **The kernel JIT hash covers the whole `src`** (in `CYCLES_KERNEL_PATH`): editing any
  host file triggers a 3.5-10 min kernel rebuild (in the standalone build).

### 8.2 Blender integration
- hipew6 requires `hipGetDevicePropertiesR0600` (absent in HIP 5.7) and loads
  `amdhip64_6.dll` (the driver ships `amdhip64.dll`).
- `hipewHasOldDriver` looks at the DLL's **file version**: a DLL without a version
  resource passes the check; `hipSupportsDriver` requires ≥ 60241512, which is spoofed.
- The `hipSupportsDevice` gate (`major >= 10`) is bypassed by spoofing compute capability.
- **`hipDeviceProp_t` was reordered in HIP 6** (uuid/luid first), so the buffer cannot be
  passed directly; per-field translation is needed (verified against the offset
  `gcnArchName = 396` in HIP5).
- **`hipMemoryType` differs** (Array=2 vs 10) and **`HIP_MEMCPY3D` differs**
  (`unsigned int` vs `size_t`); without translation image textures crash
  (`hipErrorInvalidValue in hipDrvMemcpy2DUnaligned`).
- The `hipDeviceAttribute_t` enum matches in these headers (checked by querying the live
  card: 23→8, 87→64, 63→32), but the values are still taken from the device properties,
  because HIP 5.7 does not support some attributes.
- **MSVC link.exe rejects forwarders in `.def`** (`name=amd64.name` → LNK2001)
  → the forwarders are generated in C.
- **JIT is disabled in the Windows Blender build**: the file
  `lib/kernel_<arch>.fatbin.zst` is required; the kernel is built from `.../cycles/source`
  of the installed Blender. **A minor Blender version change means the kernel has to be
  rebuilt** (different `KernelGlobals` ABI).
- **A Steam update** wipes the added files → run the installer again.
- PowerShell 5.1: a `.ps1` without a BOM is read as ANSI and breaks on Cyrillic;
  a `.cmd` with `chcp 65001` and Cyrillic below it breaks as well (cmd re-reads the file).
- Blender 5.3: the compositor moved to `scene.compositing_node_group` (in 4.x it was
  `scene.node_tree`); the self-test supports both.
- The "compositor=0" reports in old logs are an artifact of that API change;
  the final version reports `compositor=1`.

### 8.3 From the standalone port history (useful as context)
- Kernel compilation on the first render: 3.5 min (volume set ~10 min).
- There used to be crashes on `sky_texture` plus a complex shader; they were fixed by patching
  `shade_volume.h` (unconditional albedo).
- The driver race workaround there too: `render-retry.bat` (process retries),
  "crashes are always early, 5-10 attempts get a result".

---

## 9. Hypotheses that are still alive (with mechanism and test)

### H4. Use-after-free/race on an object that is copied at kernel launch

Given: the crash is a `++refcount` on an object with a "half" pointer; the write
address points at a heap block where the upper dword of a real pointer used to live. This
is the classic "block was freed, memory got reused, and somebody still holds a
`shared_ptr`".

Test: enable `LocalDumps` for `blender.exe`
(`HKLM\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps\blender.exe`,
`DumpFolder=%TEMP%\cyclesrx_dumps`, `DumpType=2`), catch a crash, then
resolve the stack addresses into "export+offset" against the table of 554 exports of
`amdhip64.dll` (a script for this already exists). In addition, PageHeap for
`blender.exe`: a UAF then becomes a crash at free time.

### H5. A bug in this runtime version (5.7) that was fixed in 6.x/7.x

Test **without installing a driver**: the shim can load a given DLL:
`set CYCLESRX_HIP_RUNTIME=C:\path\amdhip64.dll`. An `amdhip64.dll` from a recent
Adrenalin or HIP SDK 6.x/7.x for Windows is needed. Check: (1) `hipGetDeviceCount`,
(2) whether our gfx803 ELF loads (`hipModuleLoadData`), (3) the crash rate over a
series of 16-24 runs. If the new runtime refuses to load gfx803, that is an answer
too (a dead end on this branch).

### H6 is **closed**. The trigger is the launch of `kernel_gpu_prefix_sum` itself

The hypothesis was "state after the first six launches is to blame" (the log shows two
stream handles). Test: `CYCLESRX_HIP_WARM_PREFIX=1` runs `prefix_sum`
right at `hipModuleGetFunction`, before everything else, with `n=0` (safe: the kernel
body sits entirely under `if (num_values >= local_size)` and does not execute at `n=0`).

Result: 3/12 successes, and every crash happened **at zero launches in the log**, that is,
the process dies inside the warm-up, at the very start. So:

- state after the first six launches is irrelevant;
- binding to a particular stream/queue is irrelevant (in compat mode all copies and
  launches go through `hipStreamDefault` anyway);
- **the trigger is the launch of this function** (its first launch in the process; in
  successful processes the next two pass).

### H10. What is special about this function (a new question)

It has to be explained why `kernel_gpu_prefix_sum` is the one that breaks:

- arguments: `(ccl_global int *counter, ccl_global int *prefix_sum, int num_values)`,
  8 + 8 + 4 = 20 B of kernarg, and this is the **smallest** kernarg in the early set;
- launch: `grid=(1,1,1)`, `block=(1024,1,1)`, `shared=0`, work_size = `sort_buckets`
  (tens), so more than half the threads do nothing (`num_values <
  local_size`, the body is skipped);
- called from `PathTraceWorkGPU::compute_sorted_queued_paths` (compaction).

Candidates: (a) marshalling of a small kernarg in HIP 5.7; (b) lazy creation of a
per-function object that this time is freed by another thread;
(c) some optimization path for an "obviously empty" launch. Testable
consequences: if the kernarg is the issue, adding an unused 4th argument
(24 B, a multiple of 8) or launching with `extra` instead of `kernelParams` should change
the frequency; if the per-function object is the issue, changing the order of
`hipModuleGetFunction` (obtaining `prefix_sum` first) should move the crash to another
function.

### H7. The code object (our clang 17) as the trigger
Build the kernel with `-O1` (Blender itself recommends `-O1` for Vega) and/or with another
`--mcode-object-version`, run 16 processes per variant.

### H8. Hardware (VRAM/power)
VRAM stress through HIP: allocate 6 GB, write/read with verification, 30-60 min.
Plus, if access to a second gfx803 card appears.

### H9. TDR
Raise `TdrDelay` to 60 and reboot. Low priority: the current crashes leave no
dumps, so there is probably no reset.

---

## 10. Constraints the solution has to respect

1. It has to work on **this** hardware: one RX 580 (gfx803), Windows 11 26200,
   driver 31.0.21925.1001 (HIP 5.7). There is no second card.
2. Reinstalling the OS is **not allowed**; a reboot is fine (consent given).
3. Editing `blender.exe` and Blender's files is **not allowed** (apart from adding the two
   new files and the manifest), otherwise normal operation and updates break.
4. The user is not only the author but also an "ordinary user": the solution has to
   install through the installer (`Install-CyclesRX.cmd`) and roll back (`-Revert`).
5. The driver and its files are not modified; **load substitution** of the runtime by the
   shim (`CYCLESRX_HIP_RUNTIME`) and adding own files next to Blender are allowed.
6. Background renders can retry the process (`Render-Retry.cmd`), interactive use cannot:
   a crash in interactive use loses the session.

---

## 11. Questions for external review

1. Does `amdhip64.dll` HIP 5.7 on gfx803 have a **known** refcount/UAF bug in
   `hipModuleLaunchKernel` (offset `+0x3a8d72`), and is it fixed by a particular
   runtime version/flag? If so, which minimal set of files has to be swapped.
2. Why does the failure happen strictly on the **first** `prefix_sum` (launch seven), if
   synchronizing after every launch does not help, and moving the launch to module load
   time only moves the crash there (warm-up, §5.1)? Which driver structures are
   created/destroyed exactly on the first launch of a particular function (kernarg
   template, code object mapping, hsa "signal"/"queue" objects)?
3. The `prefix_sum` warm-up at load time has already been tested and did not help (the crash
   simply moved to load time, §5.1). Which **other** lazy initialization points make
   sense to warm up, or conversely to isolate, before Blender starts calling
   `prefix_sum`?
4. Is there a way to make Cycles **not** call `compute_sorted_queued_paths` /
   `prefix_sum` (a setting, env, a scene property), and what does that cost in quality?
5. If only what is under our control (the shim) is changed, which API sequences
   are worth trying: `hipMemAdvise`/`hipMemPrefetchAsync` before the launch,
   `hipStreamCreateWithPriority`, `hipGraph*`, `hipModuleLoadDataEx` with options,
   `hipFuncSetAttribute`, `hipDeviceSetLimit`? Which of these actually changes
   the internal command-submission path in HIP 5.7?
6. What is the cheapest way to get a symbolized crash stack without
   installing WinDbg (`cdb` is probably not present on the system), to see which
   object was freed?
7. Is a solution of the form "put a custom amdhip64.dll next to Blender and enable it via
   env in the launcher" acceptable for an "ordinary user", or is it better
   to look for a workaround inside the stock runtime?

---

## 12. Second round: minimal reproducer and exact localization

What follows is what was established after the first dossier. It changes the problem
statement: the crash reproduces **without Blender and without rendering**, in 1.5 seconds per process.

### 13.1 Reproducer (the instrument that was missing)

`tools/cyclesrx/repro/repro_prefix.c` (+ `repro_run.py`, `build_repro.bat`):
`hipInit → hipModuleLoadData(our gfx803 code object) → hipModuleGetFunction →
hipMalloc ×2 → one hipModuleLaunchKernel → exit`. A series of 8-12 processes
takes 15-20 seconds, so the frequency resolution is 10-30 times better than with full
renders.

| Stage (`--stage=`) | What it does | Result (n=12) |
|---|---|---|
| `load` | module load only | 12/12 OK |
| `get` | + `hipModuleGetFunction` | 12/12 OK |
| `sync` | + 5 × `hipStreamSynchronize` | 12/12 OK |
| `launch` | + launch of `kernel_gpu_prefix_sum` | **1/12 OK (92 % crashes)** |

Loading, function lookup and synchronization are safe; **only the launch**
breaks.

### 13.2 Any launch with device pointers crashes (n=8 per kernel)

| Kernel launched first | OK |
|---|---|
| `kernel_gpu_integrator_shade_surface` | 0/8 |
| `kernel_gpu_integrator_init_from_camera` | 0/8 |
| `kernel_gpu_integrator_intersect_closest` | 0/8 |
| `kernel_gpu_integrator_queued_paths_array` | 0/8 |
| `kernel_gpu_integrator_shade_background` | 0/8 |
| **`kernel_gpu_integrator_reset`** | **8/8** |

The clue is in the metadata: `integrator_reset` has **no `global_buffer` at all**
(its only argument is `by_value`), so the driver has nothing to look up in its memory
object table. The others have device pointers, and it is their teardown that crashes.

### 13.3 What VEH says (the exact culprit)

The shim can install a vectored exception handler (`CYCLESRX_HIP_VEH=1`): it dumps the
registers and the stack unwound through `.pdata` via `RtlVirtualUnwind`. Real dump:

```
VEH: AV WRITE addr=0x1E400000008 rip=amdhip64.dll+0x3A8D72
  rbx=0x1E400000000   rcx=0x1E400000000      <- corrupted pointer
  rdx=0x1E4E50A3100   rbp=0x1E4E50A3100      <- REAL pointer to the object
  rsi=0x1E4E50FAF80                          <- the "kernel parameters" object
  #01 amdhip64+0x3BED70   #02 amdhip64+0x3BADA4   #03 amdhip64+0x11CAD8
```

Disassembly at `amdhip64+0x3BED20` shows that this is **kernel argument
teardown**: three pointer arrays with bases `rbp + *(u32*)(rsi+0x34)`,
`+0x38`, `+0x3c` and counts at `*(u32*)(rax+0x40)`, `+0x44`, `+0x48`; for every
non-empty entry `release()` is called (the very `+0x3A8D60` where `edi = -1`).
The array holds `0x1E400000000` = `0x1E4E50A3100` **with its low dword zeroed**.

Conclusion: the driver walks its memory object array with a wrong count/stride and
calls `release()` on an entry that should not be there.

### 13.4 What was tested and does not work

| Attempt | Result |
|---|---|
| `extra` (packed kernarg) 20 / 24 / 32 / 280 bytes | **hipErrorInvalidValue in every case**: this driver does not accept `extra` at all (the first "12/12" reading was a false positive: the process did not crash, but the launch did not happen either; `--strict` was added to the reproducer) |
| pause 50 / 200 / 1000 ms before the launch | 0-1/12: not a race with time |
| obtain all 78 functions first | 0/12 |
| `HIP_LAUNCH_BLOCKING=1` | 0/12 |
| `HIP_ENABLE_DEFERRED_LOADING=0` | 1/12 |
| `AMD_DIRECT_DISPATCH=0` | 0/12 |
| `HIP_FORCE_DEV_KERNARG=1` | 1/12 |
| `prefix_sum` warm-up at load | the crash moves to load time (3/12) |
| CPU emulation of `prefix_sum` in the shim | the emulation runs (128 values), but the crash moves to the first `hipStreamSynchronize`, which proves the other launches are corrupted too |
| VEH skipping the "garbage" `release()` | the first AV can be skipped, but the next AV is an **execute** (`ExceptionInformation[0] = 8`) at an address inside `amdhip64+0x12292D0`, so the vtable/function pointer is already corrupted |

### 13.5 Mini kernel: where the boundary is (hypothesis confirmed)

Mini kernels were built with the same compiler and toolchain
(`tools/cyclesrx/repro/mini_prefix.cpp`): same argument shape `(int*, int*, int)`,
but no Cycles dependencies: 8 KB of code.

| Variant | kernarg | hidden args | Launch |
|---|---|---|---|
| mini kernel, no `__ockl` | **20 B** | none | **8/8 OK** |
| mini kernel with `__ockl_get_local_size(0)` in a never-executed branch | **280 B** | the same 15 as Cycles | **0/8 (7 crashes + 1 error)** |
| the real `kernel_gpu_prefix_sum` | **280 B** | 15 | 0/8 |

This is the key result: **it is not Cycles and not the module size**; an eight-kilobyte
kernel with hidden arguments crashes exactly the same way, and without them it works
every time. The trigger is therefore the code object metadata: the presence of COV5 hidden
arguments (`kernarg_segment_size` 280 instead of 20).

`tools/cyclesrx/gen_kernargs.py` confirms: all 78 Cycles kernels have
hidden arguments, `kernarg_segment_size` from 264 to 400 B (272 ×7, 280 ×15,
288 ×17, 392 ×14, 400 ×14, …).

Practical consequence: this cannot be worked around at the level of an individual kernel.
Hidden arguments are present in **all** Cycles kernels (they appear because of
`blockDim`/`get_local_size` usage, which the whole render kernel needs). Only "another
driver", "another runtime" (closed, see 12.7) or "another code object format" (COV4)
remain.

### 13.6 Another runtime: closed

| What was tried | Result |
|---|---|
| `amdhip64_7.dll` from `rocm_sdk_core` 7.2 (607 MB, `repo.radeon.com`) | AV **inside DllMain** at `LoadLibraryA` (`amdhip64_7.dll+0x4C7FE1`, read 0x8660), before `hipInit`: the 7.x runtime needs a 7.x driver |
| `amdhip64.dll` from the HIP SDK 5.7.1 installer (`Packages/Drivers/Display/WT6A_INF/AMDOCL/`, 21.7 MB, build of 2023-12-22, a different build from the one in the system) | AV during init (`amdhip64.dll+0x44ACD7`, read 0x10) |

Conclusion: with the installed KMD only its own runtime build works
(`10.0.3584.0`), and a newer driver for Polaris is not available (legacy).
Branch H5 is closed.

**A trap I walked into myself (important for the user):** if a directory containing
`amdhip64_7.dll` ends up in `PATH`, Blender 5.3 picks it up **instead of** our
shim (hipew6 iterates the names `amdhip64_6.dll` → `amdhip64_7.dll`) and crashes in its
DllMain. From the outside this looks exactly like our problem, but it is not.
Check: `echo %PATH% | findstr /i rocm`. After cleaning `PATH` the series gave 6/12 (50 %)
again, and `Render-Retry.cmd` rendered on the 3rd attempt.

### 13.7 COV4: no crashes, but it does not compute

The module flags conflict was bypassed: in a copy of the SDK
(`tools/cyclesrx/make_cov4_sdk.py`) the `amdgpu_code_object_version` flag in
`amdgcn\bitcode\*.bc` is changed from `500` (COV5) to `400` (COV4) via
`llvm-dis` → edit → `llvm-as` (59 files), while `bin`, `include`, `lib` are linked as
junctions to the real SDK. The build then runs with `CYCLESRX_HIP_SDK=<copy>` and
`--code-object-version=4`.

Result on the minimal example (same 5-line kernel, same sources):

| Code object | Metadata | kernarg | hidden | Launch (n=8) |
|---|---|---|---|---|
| COV5 | `amdhsa.version = [1, 2]` | 280 B | 15 | **7 crashes out of 8** |
| **COV4** | `amdhsa.version = [1, 1]` | **80 B** | **7** | **8/8 OK** |

That ties the crashes to the COV5 path in the driver. **However**, COV4 changes the
memory model, which is unacceptable for the real kernel:

| Metadata field | COV5 | COV4 |
|---|---|---|
| `private_segment_fixed_size` | **0** | **16 384 B per thread** |
| `uses_dynamic_stack` | **true** | the field is absent |
| `kernarg_segment_size` | 280 | 80 |

In COV5 the kernel takes private memory from the dynamic stack (the runtime allocates it
via `hidden_private_base`), while in COV4 the compiler bakes in a static 16 KB per thread.
The driver does not provide such private memory for gfx803, hence garbage in the
computation and hangs (to the user this looked like "the lighting is computed wrong" and
screen flicker). COV4 is closed as a working option; the files and the
script are kept for the record.

**Closed on 11 December: COV4 was not needed for the shadows.** The real cause of the shadow
problem was not the dynamic stack but the path `integrate_intersect_shadow_opaque` →
`scene_intersect_shadow` → the out-of-line (noinline) `bvh_intersect` from `bvh/traversal.h`:
on gfx803 it returns an unstable result (two identical runs differ on 11 % of pixels),
which makes flat faces lose all direct light. The inlined transparent-shadow path
(`bvh/shadow_all.h`) computes correctly. The fix is patches
`0006-shadow-ray-offset-flat` and `0007-shadow-transparent-path`
(see `docs/08 §9`).

### 13.8 FIX: the `release()` hook: no crashes, the image did not change

**What was done.** In the shim one driver function is replaced in memory:
`release()` at `amdhip64+0x3A8D60` (variable `CYCLESRX_HIP_HOOK_RELEASE`,
enabled by default):

1. on entry to `release()` the pointer is checked: if `(ptr & 0xFFFFFFFF) == 0`
   (exactly our corruption signature) or the page is not readable (`VirtualQuery`), the
   function returns 0 **without touching memory**;
2. in all other cases control goes to a trampoline that executes the copied
   5-byte prologue (`48 89 5C 24 08` is `mov [rsp+8], rbx`) and
   jumps to `+5`, so the original code runs as before.

Installation: a gateway page is allocated next to the driver (`VirtualAlloc` within
±1 GB so that `E9 rel32` fits), the gateway does an absolute `jmp` to the handler
(`FF 25 00 00 00 00` + address), the driver prologue is patched to `E9 rel32` to the
gateway, the page is returned to its original protection, `FlushInstructionCache`. Before
patching, the prologue signature is checked; with a different driver build the hook is
simply not installed (the log says "signature mismatch").

Why this is correct: a garbage pointer (one with its low dword zeroed) is
not an object any more, there is nothing to free there; skipping it only leaks one
driver structure per launch. Real objects are still freed through the
trampoline.

**Results (same machine, same driver, COV5 kernel):**

| Check | Before the hook | With the hook |
|---|---|---|
| launch series | 6/12 (50 %) | **12/12, crash=0** |
| parity with CPU on the 12-feature scene | `max=0.0196`, `mean=1.8e-5`, 0.02 % of pixels | **exactly the same numbers** |
| feature tests | 12/12 OK | **12/12 OK** |
| speed (320×200, 32 spp) | 4.64 s | 4.61 s |

The log shows the moment itself: `release(): skipped garbage pointer
0x2B900000000`, which is exactly the value that used to kill the process.

**What this means.** Crashes on gfx803 no longer block the work: the Cycles GPU render
is stable and the result matches the previous one (the hook affects only the failure
branch). There is one limitation: the workaround is tied to a specific driver build
(`amdhip64.dll` 10.0.3584.0) through the offset `+0x3A8D60`; another version needs the
offset recomputed (the prologue signature is checked, and on mismatch the hook
is disabled and we are back to the previous 50 %).

### 13.9 Next steps (by cost and probability)

1. **COV4 code object.** `clang++ -mcode-object-version=4` hits the module flags
   conflict with `amdgcn\bitcode\hip.bc` (it is COV5). Bypass: copy the
   `bitcode` directory to temp, fix the `amdgpu_code_object_version` flag in `hip.bc` via
   `llvm-dis` → edit → `llvm-as` (both are in the SDK), and build the kernel with
   `-mcode-object-version=4`, pointing at that directory. This is the only remaining
   way to check that the COV5 path in the driver is really the cause.
2. **Report to AMD.** There now is an 8 KB reproducer and 5 lines of source
   (`tools/cyclesrx/repro/mini_prefix.cpp` + `mini_hidden.hsaco`), a ready
   bug report: "HIP 5.7, gfx803, Windows 11: `hipModuleLaunchKernel` crashes in
   `amdhip64+0x3A8D72` inside `release()` for a kernel whose metadata carries
   COV5 hidden arguments; without hidden arguments it does not crash".
3. **Practice for now** is `Render-Retry.cmd`: retrying the process produces the render
   (verified, 1-4 attempts); interactive use needs a Blender restart after a crash.
4. ~~Going through env flags, `extra`, warm-ups, stream/sync~~ is closed, no effect.

---

## 13. Artifact map (what lives where)

```
CyclesRx/
├── docs/09-blender-integration.md      integration architecture and results
├── docs/10-stability-brainstorm.md     stability brainstorm (9 hypotheses)
├── docs/11-full-dossier.md             THIS document (§12 is the second round)
├── tools/cyclesrx/repro/                minimal reproducer (1.5 s/process):
│                                        repro_prefix.c, build_repro.bat, mini_prefix.cpp
├── tools/cyclesrx/repro_run.py          reproducer run series + 95% CI
├── tools/cyclesrx/gen_kernargs.py       code object metadata parsing (kernarg layouts)
├── tools/cyclesrx/
│   ├── hip_shim/  gen_shim.py, shim.c, props5_tu.c, props6_tu.c,
│   │              gen/shim_forward.c, gen/rx_attrs.h, include/hipew*.h,
│   │              build_shim.bat → amdhip64_6.dll (125 exports)
│   ├── build_kernel.py    gfx803 kernel from Blender sources
│   ├── cyclesrx.ps1       installer (+ -Revert / -DryRun)
│   ├── selftest.py        self-test (device/render/denoise/compositor/PNG)
│   ├── verify_features.py 12-feature scene + comparison with CPU
│   ├── viewport_check.py  GUI viewport check
│   ├── test_stability.sh  run series and crash statistics
│   ├── diag_crash_sites.sh RIP offset, write address, last kernel
│   ├── Render-Retry.cmd    background render with retries (+ forced GPU)
│   └── package.py          builds dist/CyclesRX
├── dist/CyclesRX/         ready package (installer + files/)
├── patches/cycles-gfx803/ 5 patches for the standalone Cycles build
└── work/cycles/           Cycles 5.3 tree (for standalone)
```

Logs: `%TEMP%\cyclesrx-hip.log` (shim), `%TEMP%\blender.crash.txt` (stack),
`build/tmp/crashsite/shim_*.log` (launch sequences per run).
