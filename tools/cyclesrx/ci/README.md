# CI: building `kernel_gfx803` when Blender ships

The point: Blender updates, and a day later there is a new bundle. Nobody builds
it by hand.

## Files

| File | Purpose |
|---|---|
| `.github/workflows/kernel-gfx803.yml` | triggers, steps, artifacts, release |
| `tools/cyclesrx/ci/kernel_job.py` | metadata, build, install, checks, packaging, manifest |

The kernel is built with `build_kernel.py --patches auto`: the script copies the
Cycles sources out of the installed Blender into `build/tmp/kernel-src` and
applies the kernel patches (`0005` volumes, `0006` and `0007` shadows). Without
them the kernel comes out clean and shadows on flat faces break. The first full
run caught exactly that.

Each `/check` runs its own Blender process: `verify_features.py` accepts one
`--only-*` per run, and a second flag is dropped without a word.

## Running it by hand

The same script is the local "rebuild after a Blender update" routine.

```bash
# what is built already, and does it match this blender.exe
python tools/cyclesrx/ci/kernel_job.py --blender blender-test --skip-build --check none --no-package

# full cycle with the shadow check
python tools/cyclesrx/ci/kernel_job.py --blender blender-test --check shadow

# several checks in one run
python tools/cyclesrx/ci/kernel_job.py --blender blender-test --check shadow --check cryptomatte

# force a rebuild and run everything
python tools/cyclesrx/ci/kernel_job.py --blender "C:/Program Files/Blender Foundation/Blender 5.3" --force --check full
```

Exit codes: `0` the kernel is built and the checks passed, `2` the build or a
check failed, `3` no toolchain or no Blender folder.

## Runner

The runner is the same machine with the RX 580. The build needs clang 17 (LLVM 18
and newer do not know gfx803), the checks need the real GPU. Register it once, as
administrator:

```powershell
mkdir C:\actions-runner; cd C:\actions-runner
Invoke-WebRequest -Uri https://github.com/actions/runner/releases/latest/download/actions-runner-win-x64.zip -OutFile runner.zip
Expand-Archive runner.zip -DestinationPath .
.\config.cmd --url https://github.com/<owner>/<repo> --token <RUNNER_TOKEN> `
             --labels self-hosted,windows,x64,gfx803 --name rx580-gfx803 --runasservice
```

The labels in the workflow are `[self-hosted, windows, x64, gfx803]`. If they do
not match, the job never finds the runner.

What the runner needs (details in `docs/06`):

- HIP SDK 5.7.1 in `%CYCLESRX_HIP_SDK%`: clang 17 and the device libs, the driver
  is not needed;
- the STL from VS 17.8 in `tools/third_party/msvc-stl-1438`, copied out of the
  Visual Studio install as described in `docs/06`; it is not in git;
- `zstd_compress.exe` in `build/hip/bin`, built together with Cycles;
- an installed Blender with the Cycles sources in
  `scripts/addons_core/cycles/source` (they are part of the Windows release) and
  write access to its folder, because the job installs the kernel into `lib` and
  the shim next to `blender.exe`;
- Python 3.10 or newer in PATH.

## How it fits the installer

The job does not replace `cyclesrx.ps1`. It builds and verifies the bundle; the
install lives on the user machine and stays with the installer, its metadata
check, its refusal on a foreign version and `-Revert`. The artifacts (the kernel
with metadata, `manifest.json` and the zip) can be copied into
`dist/CyclesRX/files/` and shipped as a regular bundle.

## What counts as success

`manifest.json` has `verify_ok: true` and records the kernel sha256 and the
Blender version. `verify_<check>.log` has `CYCLESRX_RESULT: OK` and
`CYCLESRX_CHECK:` lines with `OK` or `SKIP`. The kernel in `dist/ci/` matches the
one inside the zip by sha256.
