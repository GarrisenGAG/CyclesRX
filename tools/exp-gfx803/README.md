# Experiment: does the driver HIP execute gfx803 code objects

This is a test of the hypothesis the whole project depends on.

## What we do

1. Compile a trivial kernel `hello.hip` for **gfx803** with a third-party clang (LLVM 17,
   the last version that still has gfx803).
2. Load the resulting code object through `amdhip64.dll` from the AMD driver (HIP 5.7),
   without the ROCm SDK.
3. Launch it and check the result.

## Reproduction

```bash
# 1. kernel -> gfx803 code object
tools/toolchain/llvm17/bin/clang++.exe -x hip --offload-arch=gfx803 \
  --cuda-device-only -nogpuinc -nogpulib -O3 -c hello.hip -o hello.hsaco

# 2. host loader (built with MSVC, see build_probes.bat in ../probe)
cl /nologo /O2 host_hip_module.c /Fe:host_hip_module.exe

# 3. run
./host_hip_module.exe hello.hsaco
```

## Result (2026-12-01, RX 580 2048SP, driver 31.0.21925.1001)

```
hipModuleLoadData -> hipSuccess (0)  <-- the key test
hipModuleGetFunction("k") -> hipSuccess
hipModuleLaunchKernel -> hipSuccess (0)
hipDeviceSynchronize -> hipSuccess (0)
result = 42.000000 (expected 42.0)
VERDICT: OK - the driver executes a gfx803 code object
```

## Limit of the experiment

The kernel uses no builtin variables (`threadIdx`, `blockIdx`) and no math from the
device-libs. The next step is to build a full Cycles kernel for gfx803, which requires
device-libc++ and device-libs (ocml/ockl). That is phase P1 in `docs/05-roadmap.md`.
