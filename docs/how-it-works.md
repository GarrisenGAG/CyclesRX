# How it works

This is the long version of the two paragraphs in the README: what exactly
keeps gfx803 out of Cycles, what the shim does about it, and why the driver
crash is still there.

Everything here was measured on an RX 580 2048SP (gfx803), Windows 11 26200,
Adrenalin 31.0.21925.1001 (HIP 5.7), Blender 5.3.0.

## The gates

Blender 5.3 builds Cycles against HIP 6 and expects the driver to speak HIP 6.
On this machine there are seven separate reasons why a stock install cannot use
an RX 580:

1. **Device gate.** `hipSupportsDevice()` in `device/hip/util.h` accepts only
   compute capability 10 and up (RDNA1). Polaris is 8.0, so the card never
   reaches the device list.
2. **Driver version.** `hipSupportsDriver()` wants HIP driver 6.2.41512 or
   newer. The Adrenalin runtime reports 50731541, i.e. HIP 5.7.
3. **Library name.** hipew6 loads `amdhip64_6.dll`. The driver ships
   `amdhip64.dll`.
4. **Missing symbol.** hipew6 resolves `hipGetDevicePropertiesR0600`; HIP 5.7
   exports `hipGetDeviceProperties` instead. This is the only one of the 125
   required names the driver lacks.
5. **Struct layouts.** `hipDeviceProp_t`, `hipMemoryType`, `HIP_MEMCPY3D` and
   friends are different between HIP 5 and HIP 6.
6. **Kernels.** The Windows build of Blender has no JIT: Cycles looks for
   `lib/kernel_<arch>.fatbin.zst` and there is no gfx803 variant. A kernel has
   to be built and placed there.
7. **Stability.** The HIP 5.7 runtime on gfx803 has a race that kills about
   half of all processes. More on that below.

Patching `blender.exe` in place would have covered 1–3 and part of 5, but it is
a 127 MB binary with inlined checks in several translation units, and every
Steam update would undo it. Building Blender from source would work, but it
needs the full `lib/windows_x64` dependency set (several GB) just to produce
one installer. The shim covers all of 1–5, needs nothing from the user beyond
two files, and can also implement workarounds for 7 — which is why it exists.

## Architecture

```
Blender 5.3 (blender.exe, untouched)
   │  hipew6: LoadLibrary("amdhip64_6.dll"), 125 GetProcAddress calls
   ▼
amdhip64_6.dll                      the shim (57 KB, two source TUs + generated code)
   │  • 101 forwarders straight into the real runtime
   │  • hipGetDevicePropertiesR0600    HIP 5 -> HIP 6 field translation
   │  • hipDeviceGetAttribute          values from cached properties, cc spoofed to 10.0
   │  • hipDriverGetVersion            60241512 (the real number goes to the log)
   │  • hipDrvMemcpy2DUnaligned / hipMemcpyParam2D / hipDrvMemcpy3D
   │      hipMemoryType remap (HIP 6 -> HIP 5), HIP_MEMCPY3D rebuilt (size_t -> uint)
   │  • hipPointerGetAttributes        memoryType remapped back
   │  • stream / memcpy / memset / synchronize
   │      compatibility mode: default stream, synchronous copies, polling
   ▼
C:\Windows\System32\amdhip64.dll    driver HIP 5.7, untouched
   │  hipModuleLoadData(ELF for gfx803)
   ▼
kernel_gfx803.fatbin.zst            Cycles 5.3 kernel, clang 17, gfx803
```

The installer adds only the shim, the kernel and a manifest:

```
<Blender>\amdhip64_6.dll
<Blender>\<version>\scripts\addons_core\cycles\lib\kernel_gfx803.fatbin.zst
<Blender>\.cyclesrx\manifest.json
```

`blender.exe`, its DLLs and the existing kernels are not modified. `-Revert`
reads the manifest, deletes what was added and restores backups if a file had
to be overwritten.

## The shim

`gen_shim.py` reads the hipew headers from a Cycles tree and generates the
forwarders from the typedefs, so the compiler checks every signature against
the header. The export list is whatever hipew6 asks for (125 names); the
generated `.def` is a reference manifest only, the actual exports come from
`__declspec(dllexport)`.

Two separate translation units handle the device properties: `props5_tu.c`
compiles against the HIP 5 header layout, `props6_tu.c` against HIP 6, and
`rx_props.h` is a neutral struct between them. Passing one layout through as
the other corrupts fields silently; the split makes the compiler do the work.
The offsets were checked against the live driver — `gcnArchName`, for example,
arrives at offset 396, which is what the HIP 5 header says.

Attribute values mostly match between the two headers (`ComputeCapabilityMajor`
is 23, `WarpSize` 87, `MultiprocessorCount` 63), but some HIP 5.7 attributes
return errors, and Cycles would turn that into a device error. The shim answers
from the properties it already has cached and reports compute capability 10.0
so the RDNA check passes.

The compatibility mode is a set of switches for the crash below. None of them
fixed it; the mode that ships is the least surprising one: default stream,
synchronous copies, `hipStreamQuery` polling instead of a blocking wait. The
individual switches can be overridden with environment variables — they are
listed in [tools/cyclesrx/README.md](../tools/cyclesrx/README.md).

## The kernel

Blender's Windows build cannot JIT, so the kernel is a file compiled ahead of
time. `build_kernel.py` reproduces the command line Cycles uses in
`device_impl.cpp::compile_kernel`, with one detail that matters:
`-amdgpu-early-inline-all=true`. Without it the module loads and the render
comes out black without a single error — device functions are not inlined, and
this runtime cannot follow the calls.

The build uses clang 17 from HIP SDK 5.7.1 (clang 18 dropped gfx803), the
device libraries from the same SDK, and a Visual Studio 17.8 STL: the MSVC STL
that ships with current VS refuses to compile under clang 17 (`error STL1000`).
The result is a clang offload bundle, 5.3 MB, with 78 `kernel_gpu_*` entry
points. The driver's `hipModuleLoadData` accepts it as is. Compressed with zstd
it is 1.5 MB, which is what ships.

Compilation takes about 3.5 minutes. That is also why the kit ships a prebuilt
kernel instead of asking the user to build one: there is no toolchain on a
normal machine, and the kernel ABI is tied to the Blender version anyway.

## The crash

About half of all GPU processes used to die with an access violation inside
`amdhip64.dll`. That is fixed now — the fix and its cost are at the end of this
section — but the analysis is what the fix came out of, so it stays. The facts, all from crash logs and
disassembly of the installed DLL:

- RIP is always `amdhip64.dll+0x3a8d72`. At `+0x3a8da0` there is
  `mov eax, 1` / `lock xadd [rcx+8], eax` — an increment of a reference count
  at offset 8 of some object, reached through an indirect call.
- The write address is always `0x<heap-hi32>00000000 + 8`: the upper half of
  the pointer is a real heap address, the lower 32 bits are zero.
- It happens on the first launch of `kernel_gpu_prefix_sum` from
  `PathTraceWorkGPU::compute_sorted_queued_paths` — launch #7 of an otherwise
  identical sequence, grid (1,1,1), block (1024,1,1), 20 bytes of arguments.
  Every successful run executes the same launch without trouble.
- There is no TDR: `TdrDelay` is 8 s, no event 4101, no live kernel dumps from
  these crashes. The GPU is not being reset; the host process dies.
- A standalone Cycles build on the native HIP 5 API, without the shim, crashes
  at the same offset. It is not the struct translation.

The failure rate stayed inside the noise for every configuration I tried
(8–24 runs each, base rate ~56 %):

| Change | Runs | Success |
|---|---|---|
| base (compatibility mode) | 54 | 56 % |
| one shared stream for all queues | 8 | 38 % |
| mutex around kernel launches | 8 | 50 % |
| no host-mapped memory | 8 | 75 % |
| no `hipDeviceLmemResizeToMax` | 8 | 50 % |
| runtime warm-up in `hipInit` | 8 | 62 % |
| single-threaded render (`-t 1`) | 8 | 38 % |
| raw ELF instead of a clang bundle | 8 | 50 % |
| synchronize after every launch | 8 | 25 % |
| `hipExtModuleLaunchKernel` | 24 | 62 % |
| `hipHccModuleLaunchKernel` | 8 | 38 % |
| warm kernel metadata at module load | 12 | 42 % |
| warm `prefix_sum` at module load | 12 | 25 % |

With n ≤ 24 and a ~56 % base rate, most of those rows are the same random
variable. The last one is the useful one: priming `prefix_sum` at module load
moved the crash to module load, not away from it. The trigger is tied to that
launch, not to some lazy initialization around it.

One more experiment belongs here because it changes the interpretation. The
shim can also compute `prefix_sum` itself, on the CPU
(`CYCLESRX_HIP_EMU_PREFIX=1`). That removes the GPU launch entirely — and the
crash moves to the first `hipStreamSynchronize` instead. So the prefix-sum
launch is where the race surfaces, not what causes it; the corrupted state is
already there and any synchronization point can expose it. The option ships
off for that reason.

What that means in practice: the renderer is reliable per process, and the
process is not. `Render-Retry.cmd` restarts it until a file appears. Crashes
happen in the first seconds, so a retry costs little. If ten attempts in a row
fail, something else is wrong — open an issue with the logs.

### The fix

The crash is a `release()` of a corrupted pointer inside the driver. The shim
now patches that one function in the loaded `amdhip64.dll`: it finds the entry
point by a 48-byte fingerprint of the prologue (on the tested build
`+0x3A8D60`), copies the prologue into a trampoline and routes calls through a
handler that skips the release when the pointer is provably garbage. The rest
of the driver is untouched, and nothing on disk is modified.

The result is written to `%TEMP%\cyclesrx-hook.status` as
`installed=1 offset=0x3A8D60 match=scan skipped=N`. If the fingerprint is not
found — another driver build — the file says `installed=0 match=missing` and
the installer warns instead of failing silently.

Measured with the hook in place: 300 out of 300 processes exited cleanly, and a
headless soak rendered 96 frames over eight hours without a single failure.

The cost is measurable too: every skipped `release()` leaks one driver object,
about 123 KB, roughly 32 per frame. Over eight hours that came to +378 MB, a
steady 44 MB/h. A CPU control run of the same soak leaked 0 MB/h, so the growth
is the skipped releases, not Blender. For a one- or two-hour render that is
50–100 MB; for a 24-hour one, about a gigabyte. It disappears completely only
if the driver's own corruption is fixed, which needs AMD.

## The shadows

There is a second defect, and it is not fixed. On gfx803 the shadow-ray
traversal returns false hits: surfaces that should be lit receive no direct
light at all.

Measured on a single plane with a point light, one sample per pixel: with the
light to the side, 83 % of the pixels are black on the GPU and 0 % on the CPU;
with the light directly overhead, 99.8 % against 0 %. The pixels that are not
black match the CPU exactly. Turning shading shadows off
(`light.use_shadow = False`) makes the GPU frame match the CPU bit for bit, so
geometry, materials, lighting, the integrator and denoising are all correct —
it is the shadow ray and nothing else.

Ruled out by experiment: the shim's switches (serialize, sync launch, single
stream, no host-mapped memory), every kernel build kept in the tree, a
self-intersection bias up to 1 mm, `-fno-fast-math`, a naive replacement for
the path-index compaction, the CPU `prefix_sum` emulation, light type, material,
world, camera, resolution, light count, and code object v4 (which crashes the
driver at the first dispatch on this Cycles).

The evidence points at the private/dynamic stack: the kernel reports
`private_segment_fixed_size = 0` with `uses_dynamic_stack = true`, both
traversals keep `int traversal_stack[192]` per thread, and an earlier
mini-kernel with a private array also completed without writing its results.

Until this is fixed, **final frames should be rendered on the CPU**; the GPU is
good for previews. `bench/probe2.py` and `bench/probe4.py` in the development
tree reproduce it in about a minute. One trap when doing so: unless you set
`prefs.compute_device_type = 'HIP'` and enable the device yourself, Blender
quietly renders on the CPU and the probe "passes" against itself.
