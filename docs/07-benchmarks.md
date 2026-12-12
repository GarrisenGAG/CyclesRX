# Measurement method

## What we measure and how

| Metric | How we take it |
|---|---|
| Frame time | `cycles` with `-f 1` and fixed spp/resolution, 3 runs, we take the median |
| Peak VRAM use | `--debug-cycles` plus the allocation log, or an external monitor |
| Kernel compile time | the `Kernel compilation finished in X s` log line (JIT path) |
| Stability | 20 frames in a row, `hipGetLastError` check, no TDR |

Hardware is fixed: RX 580 2048SP (32 CU, 8 GB), 8 CPU threads, Windows 11 26200.
Driver: state the version in every result row.

## Scenes

1. **BMW27**: the classic Cycles benchmark, ~250k triangles, HDRI.
2. **Classroom**: lots of light and glass.
3. **Simple diffuse/glass**: our own scene for smoke tests.
4. **Heavy instancing**: memory/instancing check (for example, forest scatter).
5. **Volume scene**: volume check (the worst case for split kernels).

Resolutions: 640×360 (smoke), 1280×720 (comparison), 1920×1080 (if time allows).

## What we compare against

- **CPU** (8 threads, the same Cycles 5.3): correctness reference.
- **Blender 2.93 LTS OpenCL**: speed reference, "how it was in 2021".
- **Our HIP backend on gfx803**: the thing we measure.

## Result format

`bench/results.csv`:

```
date,config,scene,res,spp,time_s,vram_mb,driver,runtime,notes
```

Example (values come from real runs, they are not invented):

```
2026-12-01,opencl-microbench,fma-loop,1048576,64,0.005,16,31.0.21925.1001,amd-opencl-3584,"1048.7 GFLOP/s"
```

Rule: only real runs go into the CSV. If a run fails, we do not add the row and write the reason
into `docs/11-full-dossier.md`.

## Numbers we already have (recon)

| Configuration | What | Result |
|---|---|---|
| OpenCL 2.0 (AMD-APP 3584.0) | compiling a trivial kernel | 51 ms |
| OpenCL 2.0 | FMA loop, 1M float4 × 64 iterations | 0.512 ms → 1048.7 GFLOP/s |
| HIP 5.7 (driver) | load/run of a gfx803 code object | OK (42.0) |

These numbers are the "hardware is alive" reference point, not a Cycles result.
