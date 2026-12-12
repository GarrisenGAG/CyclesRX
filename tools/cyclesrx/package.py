#!/usr/bin/env python3
"""Build the distributed CyclesRX bundle (dist/CyclesRX)."""

import argparse
import codecs
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))

FILES = [
    "Install-CyclesRX.cmd",
    "cyclesrx.ps1",
    "selftest.py",
    "force_gpu.py",
    "verify_features.py",
    "Render-Retry.cmd",
    "render_retry.ps1",
]

README = """CyclesRX: Cycles on older Radeon cards (gfx803 / Polaris) in Blender
====================================================================

What it is
----------
The bundle adds GPU rendering with Cycles to an installed Blender for AMD GCN
4th generation cards (RX 470/480/570/580/590, R9 Fury/Nano). AMD removed
gfx803 from ROCm and LLVM, but driver side HIP 5.7 still executes such code,
and that is what the bundle uses.

What is new in 1.0
------------------
  Shadows on flat faces (a plane, a cube) keep their direct light again: shadow
  rays take the inline path, and for flat triangles the ray origin moves along
  the normal, so the GPU frame matches the CPU one.

  The kernel no longer has to be built by hand. The CI job
  (tools/cyclesrx/ci, .github/workflows/kernel-gfx803.yml) builds
  kernel_gfx803 from the sources of the installed Blender, applies the kernel
  patches, runs the checks on the GPU and packs the bundle. The build is
  byte for byte reproducible.

  The acceptance suite grew: --only-cryptomatte (object matte, GPU against CPU)
  plus --only-procedural, --only-shadow, --only-bake and --only-light-linking.

  Standalone Cycles writes PNG and JPEG with a real view transform: OCIO when a
  config is set, gamma 1/2.2 otherwise. PNG used to be written as raw linear.

  shim 1.2: interop call log (interop: ... -> rc=N) and release() leak
  diagnostics (CYCLESRX_HIP_HOOK_DIAG=1, CYCLESRX_HIP_LEAK_FIX=1).

  Viewport interop: the gate inside blender.exe can be removed with
  tools/cyclesrx/patch_blender_interop.py, or with the checkbox in the GUI
  installer. By default the viewport still updates by copying the frame
  (docs/12 §13.1).

What it contains
----------------
  amdhip64_6.dll              shim: HIP 6 (what Cycles in Blender 5.x expects)
                              to driver HIP 5.7. Fixes the compute capability
                              for gfx80x, the driver version and the
                              hipDeviceProp_t layout, and enables the
                              compatibility mode (synchronous copies + polling);
  kernel_gfx803.fatbin.zst    the Cycles kernel prebuilt for gfx803. JIT
                              compilation is not available in the Windows build
                              of Blender, and without this file GPU rendering
                              does not start.

Install
-------
  1. Run Install-CyclesRX.cmd (double click), or use CyclesRX-Setup.exe, the
     GUI installer published next to this archive.
  2. If Blender is not found automatically, pass the folder:
       Install-CyclesRX.cmd -Blender "C:\\Program Files\\Blender Foundation\\Blender 5.3"
  3. The installer copies two files, renders a test frame on the GPU and prints
     how many attempts it took.

Updating Blender
----------------
The kernel is built from the sources of one Blender version and is bound to it:
the KernelGlobals layout differs between versions, and a foreign kernel silently
produces garbage. The installer compares the version and the sha256 of
blender.exe:
  * patch level (5.3.0 -> 5.3.1): warning and a mandatory test render, the
    install continues;
  * minor or major (5.3 -> 5.4): refused (code 2) until a bundle for the new
    version is published.
Building the kernel yourself is possible but needs the toolchain: clang 17 from
HIP SDK 5.7 and the STL from VS 17.8 (docs/06-build-windows.md), then
  python tools/cyclesrx/build_kernel.py --blender "<Blender folder>" \\
         --out build/tmp/kernel_gfx803.fatbin.zst
which takes about 8 minutes. Without the toolchain the honest path is to wait
for a new kernel bundle after a Blender update. Do not force an old kernel with
-Force.

What does not change
--------------------
  blender.exe and the rest of the Blender files are left alone. Only two files
  are added:
    <Blender>\\amdhip64_6.dll
    <Blender>\\<version>\\scripts\\addons_core\\cycles\\lib\\kernel_gfx803.fatbin.zst
  The list and the backup copies live in <Blender>\\.cyclesrx\\manifest.json.
  Full rollback: Install-CyclesRX.cmd -Revert (or -Revert -Blender <folder>).

Using it
--------
  * In Blender: Preferences, System, Cycles Render Devices, HIP. The device
    "AMD Radeon RX 580 ..." shows up in the list. Then Render Properties,
    Device = GPU Compute.
  * Viewport: Viewport Shading = Rendered works through the regular Cycles
    path. When interop is not available the frame is copied back from the GPU.
  * Compositor, denoise (OIDN on the CPU), passes, textures, volumes, hair,
    motion blur, subdivision, shadow catcher and the light tree all work as
    usual, no extra settings.

Driver limitation and the workaround
------------------------------------
Without the shim, driver HIP 5.7 on gfx803 crashes inside amdhip64.dll in about
half of the runs. This is a driver bug, not a Cycles one. The shim steps around
it: it replaces release() in the driver memory and skips the call for a pointer
that is already broken. The function is found by fingerprint, so on the tested
driver build (amdhip64.dll 10.0.3584.0) the workaround turns itself on.
  * another driver version: the installer warns, the render may crash. Use
    Render-Retry.cmd, which restarts the process until the output file appears;
  * workaround status: %TEMP%\\cyclesrx-hook.status (installed/match/skipped);
  * side effect: a skipped release() does not free the driver object, which is
    about 44 MB/h on a long render (measured over an 8 hour soak: +378 MB,
    with a CPU control run at 0). A 1 to 2 hour render grows by 50 to 100 MB;
  * current state: Install-CyclesRX.cmd -DryRun.

Diagnostics
-----------
  %TEMP%\\cyclesrx-hip.log      shim log (CYCLESRX_HIP_LOG=2 for the verbose one)
  %TEMP%\\cyclesrx_verify.log   test render log
  variables: CYCLESRX_HIP_COMPAT=0|1, CYCLESRX_HIP_SERIALIZE=0|1,
             CYCLESRX_HIP_LOG=0|1|2, CYCLESRX_HIP_CC_SPOOF=0|1

Messages you may see
--------------------
  cycles | WARNING CUEW initialization failed: Error opening the library
      This is the CUDA loader with nothing to open on a machine without NVIDIA.
      It has nothing to do with HIP: rendering goes through amdhip64_6.dll and
      the devices are listed as CPU and HIP. The message appears while devices
      are enumerated, including headless runs, and cannot be silenced without
      rebuilding Blender.
"""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--shim", default=os.path.join(HERE, "hip_shim", "amdhip64_6.dll"))
    ap.add_argument("--kernel", default=os.path.join(ROOT, "build", "tmp", "kernel_gfx803.fatbin.zst"))
    ap.add_argument("--out", default=os.path.join(ROOT, "dist"))
    args = ap.parse_args(argv)

    dist = os.path.join(args.out, "CyclesRX")
    files_dir = os.path.join(dist, "files")
    if os.path.isdir(dist):
        shutil.rmtree(dist)
    os.makedirs(files_dir)

    missing = []
    for name in FILES:
        src = os.path.join(HERE, name)
        if not os.path.isfile(src):
            missing.append(name)
            continue
        dst = os.path.join(dist, name)
        shutil.copy2(src, dst)
        if name.lower().endswith(".ps1"):
            data = open(dst, "rb").read()
            if not data.startswith(codecs.BOM_UTF8):
                with open(dst, "wb") as f:
                    f.write(codecs.BOM_UTF8 + data)

    for src, dst in ((args.shim, "amdhip64_6.dll"), (args.kernel, "kernel_gfx803.fatbin.zst")):
        if not os.path.isfile(src):
            missing.append(src)
            continue
        shutil.copy2(src, os.path.join(files_dir, dst))

    if os.path.isfile(args.kernel):
        meta_src = args.kernel + ".meta.json"
        if os.path.isfile(meta_src):
            shutil.copy2(meta_src, os.path.join(files_dir, "kernel_gfx803.meta.json"))
        else:
            sys.stderr.write("warning: no kernel metadata %s, the bundle ships without "
                             "the Blender version check\n" % meta_src)

    with open(os.path.join(dist, "README.txt"), "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(README)

    if missing:
        sys.stderr.write("missing files:\n  " + "\n  ".join(missing) + "\n")
        return 1

    total = 0
    for dp, dn, fn in os.walk(dist):
        for f in fn:
            total += os.path.getsize(os.path.join(dp, f))
    print("bundle built: %s (%.1f MB)" % (dist, total / 1e6))
    for dp, dn, fn in os.walk(dist):
        for f in sorted(fn):
            p = os.path.join(dp, f)
            print("  %-40s %8.1f KB" % (os.path.relpath(p, dist), os.path.getsize(p) / 1024.0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
