# The gfx803 (Polaris) support landscape: timeline and sources

Short version: the card stopped being "supported" not because it stopped working but because
it was cut from the software stacks. Below: by year, with links.

## Timeline

| When | What happened |
|---|---|
| 2016 | Polaris ships (RX 470/480), gfx803. Cycles rendered through OpenCL (split kernel) back then. |
| 2019–2020 | ROCm 3.x officially supports gfx803. |
| **ROCm 4.5** (2021) | AMD **cuts Polaris** from ROCm. Community workaround: `ROC_ENABLE_PRE_VEGA=1` + patches. [issue #1659](https://github.com/ROCm/legacy-rocm-build/issues/1659), [TechPowerUp](https://www.techpowerup.com/288864/amd-rocm-4-5-drops-polaris-architecture-support) |
| **Blender 3.0** (2021) | The Cycles OpenCL backend is **removed**. HIP appears (Vega+ at the time). |
| 2022 | Blender discussion: "Enable HIP on older devices" [#96740](https://projects.blender.org/blender/blender/issues/96740). Conclusion from the thread: the HIP compiler answers "unknown architecture" for `polaris10`. |
| 2023–2024 | Blender 4.x: HIP requires RDNA1+ on Windows/Linux. RX 5000 and newer are the only "supported" cards. |
| **LLVM 18** (2024) | **gfx803 support is removed from the AMDGPU backend** (GCC removed it in version 15). [gcc-cvs](https://gcc.gnu.org/pipermail/gcc-cvs/2024-September/408677.html) |
| **ROCm 7** (2025–2026) | `gfx803` and `gfx900` are no longer built by default. [changelog](https://rocm.docs.amd.com/en/docs-7.0.0/release/changelog.html) |
|| 2025–2026 | Forks that keep Polaris on ROCm 6.x appear: [Schaka/rocm-gfx803](https://github.com/Schaka/rocm-gfx803), [spy1134/rocm-gfx803](https://github.com/spy1134/rocm-gfx803) (ROCm 6.4.4), [robertrosenbusch/gfx803_rocm](https://github.com/robertrosenbusch/gfx803_rocm) |
| **2026, this machine** | The AMD driver still contains a working OpenCL 2.0 compiler for gfx803 (verified, 1048 GFLOP/s) and a HIP runtime 5.7 that sees the card and **executes gfx803 code objects** (verified, see `docs/04-strategy.md`). |

## What the timeline tells us

1. **The problem is not the hardware and not the driver. It sits in the toolchain and in the support policy.**
   The driver (closed, from AMD) still handles gfx803. The open stacks (ROCm, LLVM) do not.
2. **gfx803 is still in LLVM 17 and gone in LLVM 18.** So the "right" compiler for
   our project is LLVM **≤ 17** (or a fork with gfx803 restored). The same applies to
   `hipcc` from HIP SDK 5.7 (LLVM 15/16 inside).
3. **Cycles kernels already built and ran on gfx803**: in 2017–2021 through OpenCL,
   in 2022–2023 enthusiasts built the HIP variant with patches (thread #96740 mentions
   a successful Blender build on gfx803 under Nobara). So the task is not "write a renderer"
   but "build a toolchain and remove the gates".
4. **There is exactly one officially supported path for the old card today**: Blender 2.93 LTS
   with OpenCL (the last version with the OpenCL backend). It "works now", but it is 2021:
   no Path Guiding, no Light Tree, no new features or API.

## The choice

For our goal (modern Cycles on an RX 580 under Windows) exactly two real
options remain, plus one for later:

- **HIP bridge**: keep the kernels as they are, give them a compiler with gfx803, and remove the gates.
- **OpenCL backend**: bring OpenCL back into the Cycles 5.3 architecture (big job, the kernels
  must again be limited to a C-compatible subset).
- **Vulkan compute** (for later): one portable backend, but that is a separate
  six-month to a year project.

Option analysis: `docs/04-strategy.md`.
