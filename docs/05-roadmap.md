# Roadmap

Format: phase → tasks → acceptance criterion. The phases run in sequence, but P1 can run
in parallel with build preparation in P2.

---

## P0. Foundation (done)

- [x] Official release downloaded: Blender 5.3.0 source (MD5 verified) + Cycles standalone `v5.3.0`
- [x] Reference downloaded: Blender 2.93.18 (the last Cycles with OpenCL)
- [x] Laid out in folders (`source/`, `reference/`, `tools/`, `docs/`, `patches/`, `bench/`)
- [x] Hardware and runtime recon (`tools/probe`): `docs/01-recon.md`
- [x] Cycles 5.3 architecture walkthrough (`docs/02-cycles-architecture.md`)
- [x] Key experiment: the driver executes a gfx803 code object (`tools/exp-gfx803`)
- [x] Local toolchain: CMake 4.5.1, Ninja 1.13.2, LLVM/Clang 17.0.6

---

## P1. A toolchain that knows gfx803

Goal: a compiler that builds the **real Cycles kernel** (with `sinf`, `powf`,
`__shfl`) into a gfx803 code object, and device-libs that link in the process.

### Option P1-A: HIP SDK 5.7.1 for Windows (fast)

Inside: LLVM 15/16, where gfx803 still exists.

1. Download and install HIP SDK 5.7.1 from amd.com (admin rights, EULA needed).
2. Check:
   ```
   "C:\Program Files\AMD\ROCm\5.7\bin\clang++.exe" --offload-arch=gfx803 --genco -x hip ... kernel.cpp -o test.fatbin
   ```
   If it answers `unknown architecture`, this option is out and we go to P1-B.
3. Check that in `...\ROCm\5.7\lib\amdgcn\bitcode` the device-libs build and link
   for gfx803 (ideally the files are there; if not, P1-B for device-libs).

### Option P1-B: own LLVM 17 + device-libs (reliable)

1. Build llvm-project 17.0.6 with `-DLLVM_TARGETS_TO_BUILD=AMDGPU` (we already have a
   ready x86-clang 17, but need `llc`/`clang` with AMDGPU; the Windows LLVM build has it
   by default: check `llc --version | grep amdgcn`).
2. Build device-libs (ocml/ockl/oclc) from `ROCm/llvm-project` (branch `amd-staging`) or
   `amd/device-libs` for gfx803 with our clang 17.
3. Wrap it all in a `hipcc` script: `--offload-arch=gfx803 --genco -I <device-libs>/...`.

### Option P1-C: thin HIP header shim (if A and B both hit a wall)

Replace `hip/hip_runtime.h` + `hip/hip_fp16.h` with a minimal set of declarations
(`threadIdx`, `blockIdx`, `blockDim`, `gridDim`, `__shfl`, `__ballot`, `__syncthreads`)
that clang for amdgcn can turn into builtins. Useful as an emergency exit,
because it removes the dependency on ROCm entirely.

### P1 acceptance criterion

- `kernel/device/hip/kernel.cpp` compiles for gfx803 without `--nogpulib`
  (that is, device-libs are in place).
- The code object has no unresolved `__ocml_*`/`__ockl_*` symbols:
  `llvm-nm kernel_gfx803.fatbin` (or `llvm-objdump -t`).
- Our loader `tools/exp-gfx803/host_hip_module.exe` loads **this** code object
  (function `kernel_gpu_path_trace` is found through `hipModuleGetFunction`).

---

## P2. Minimal live backend (first image)

1. Patches (in `patches/`, as separate `.patch` files):
   - `device/hip/util.h`: `hipSupportsDevice()` allows `8.0` (gfx803) behind the env flag
     `CYCLESRX_GFX8=1`, so the default upstream behaviour does not break.
   - `device/hip/device_impl.cpp`: do not fall into the "binary kernel not found" branch;
     allow `compile_kernel()` (JIT) for gfx803.
   - `kernel/device/hip/CMakeLists.txt`: `gfx803` in `CYCLES_HIP_BINARIES_ARCH`
     (if we go through precompilation rather than JIT).
2. Build Cycles standalone: `WITH_CYCLES_DEVICE_HIP=ON`, `WITH_CYCLES_HIP_BINARIES=OFF`
   (JIT), `HIP_PATH` → our toolchain, `CYCLES_HIP_ADAPTIVE_COMPILE=1`.
3. Run a headless render of a simple scene (`cycles --device HIP ...`), 64×64, 32 spp.
4. Record the result and time in `bench/results.csv`.

**P2 acceptance criterion:** image produced, visually no different from the CPU render,
the process does not crash, TDR does not fire, the time is recorded.

---

## P3. Correctness and feature coverage

Test matrix (a scene per item, comparison against CPU):

- [ ] diffuse / glossy / glass / metallic
- [ ] shadows, shadow catcher, holdout
- [ ] volumes (volume scatter/absorption), subsurface
- [ ] motion blur, DOF
- [ ] adaptive sampling
- [ ] Light Tree / many lights
- [ ] passes (depth, normal, cryptomatte, denoising data)
- [ ] OIDN denoise (CPU) on the GPU render output
- [ ] large scenes (memory: 8 GB, textures, instancing)
- [ ] render cancel, restart, several frames in a row

**P3 acceptance criterion:** no visual artefacts, no hangs, the difference from CPU is
within Monte Carlo noise on every item.

---

## P4. Performance

1. Fix the baseline: Blender 2.93 LTS + OpenCL on the same card (BMW27 / Classroom,
   640×360 and 1280×720, 64 spp).
2. Profiling: per-kernel timings from `--debug-cycles`, experiments with:
   - `GPU_KERNEL_BLOCK_NUM_THREADS` / `GPU_KERNEL_MAX_REGISTERS` for wave64,
   - `-O2` vs `-O3`, `-ffast-math`, `-mllvm -amdgpu-*` flags,
   - split vs megakernel,
   - struct sizes (`KernelGlobals`, `KernelData`) under the 255 register limit.
3. Keep a "configuration → time" table in `bench/results.csv`.

**P4 acceptance criterion:** ≥ 50 % of Blender 2.93 OpenCL speed on the same scenes;
further gains come from the profiling results.

---

## P5. Product

- [ ] Blender 5.3 build with our Cycles (not just standalone): UI, denoise, preview.
- [ ] Installer/archive: Blender + our `lib/kernel_gfx803.fatbin.zst` + instructions.
- [ ] `tools/bootstrap.ps1` script: installs the toolchain, builds, runs a smoke test.
- [ ] User docs: "how to enable the GPU on RX 470/480/570/580/590".
- [ ] CI (GitHub Actions / local): build the patch against a new Cycles tag.

---

## P6. Expansion (after P5)

- gfx900 (Vega 56/64) and gfx1010/gfx1012 (RX 5500/5600): the same mechanism, gated by a list.
- Linux: the same patch + the community ROCm fork (rocm-gfx803 6.4.x), where the HIP runtime already
  handles Polaris.
- Vulkan backend: separate research track (`docs/04-strategy.md`, option C).

---

## Next three steps

1. Install HIP SDK 5.7.1 (or build LLVM 17 + device-libs) and run the test
   "does `kernel/device/hip/kernel.cpp` compile for gfx803".
2. While the toolchain installs, build Cycles standalone in a CPU configuration so we have a
   working binary and a debugged build pipeline.
3. Write the P2 patches and check the first render at 64×64.
