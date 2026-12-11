#!/usr/bin/env python3
"""Build the distributable CyclesRX bundle (the dist/CyclesRX folder).

Puts side by side: the installer, the self-test, the revert, the retry render
and the artifacts themselves (the shim + the precompiled gfx803 kernel). The
user runs `dist\\CyclesRX\\Install-CyclesRX.cmd`.

  python package.py                      # take the built artifacts from the project
  python package.py --kernel path.zst --shim path.dll --out dist

If <kernel>.meta.json sits next to the kernel (build_kernel.py writes it), it is
shipped as files/kernel_gfx803.meta.json — the installer uses it to check that
the kernel was built for the installed Blender version (docs/12 §8).
"""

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

README = """CyclesRX — Cycles on older Radeon cards (gfx803 / Polaris) in Blender
=====================================================================

What it is
----------
The bundle adds GPU Cycles rendering to an installed Blender for AMD
GCN 4th generation graphics cards (RX 470/480/570/580/590, R9
Fury/Nano): AMD cut their gfx803 architecture out of ROCm and LLVM, but
the driver HIP 5.7 can still execute such code — so that is what we use.

What it consists of
-------------------
  amdhip64_6.dll              shim: an adapter from HIP 6 (what Cycles in
                              Blender 5.x expects) to the driver HIP 5.7; it fixes the
                              compute capability for gfx80x, the driver version, the
                              hipDeviceProp_t layout and enables a compatibility mode
                              (synchronous copies + polling);
  kernel_gfx803.fatbin.zst    the Cycles kernel prebuilt for gfx803 —
                              JIT compilation is unavailable in the Windows build of
                              Blender, without this file GPU rendering will not start.

Installation
------------
  1. Run Install-CyclesRX.cmd (double-click).
  2. If Blender is not found automatically — specify the directory:
       Install-CyclesRX.cmd -Blender "C:\\Program Files\\Blender Foundation\\Blender 5.3"
  3. The installer copies two files, does a test GPU render and reports
     how many attempts it took.

What does NOT change
--------------------
  blender.exe and the rest of the Blender files are not touched. Only
  these are added:
    <Blender>\\amdhip64_6.dll
    <Blender>\\<version>\\scripts\\addons_core\\cycles\\lib\\kernel_gfx803.fatbin.zst
  The list and the backups — <Blender>\\.cyclesrx\\manifest.json.
  Full revert: Install-CyclesRX.cmd -Revert (or -Revert -Blender <path>).

Usage
-----
  * In Blender: Preferences → System → Cycles Render Devices → HIP;
    the device "AMD Radeon RX 580 ..." should appear in the list.
    Then Render Properties → Device = GPU Compute.
  * Viewport: Viewport Shading = Rendered — works through the regular
    Cycles mechanism (if interop is unavailable, the image is delivered by
    copying it back from the GPU).
  * Compositor, denoise (OIDN on CPU), passes, textures, volumes, hair,
    motion blur, subdivision, shadow catcher, light tree — all standard,
    no separate settings needed.

Driver limitation and the workaround
------------------------------------
The driver HIP 5.7 on gfx803 crashes inside amdhip64.dll in about half
of the runs (a driver bug, not Cycles). The shim works around it: it
patches the driver's release() function in memory and skips the call for
a known-bad pointer. The function is found by a fingerprint, so on the
verified driver build (amdhip64.dll 10.0.3584.0) the workaround turns
itself on.
  * a different driver version — the installer will warn, rendering may
    crash; then use Render-Retry.cmd (restarts the process until the file
    appears);
  * workaround status: %TEMP%\\cyclesrx-hook.status (installed/match/skipped);
  * side effect of the workaround: a skipped release() does not free the
    driver object — on a long render that is ~44 MB/h (measured on an
    8-hour soak: +378 MB; CPU control — 0). For a 1–2 hour render that is
    +50–100 MB;
  * check the current state: Install-CyclesRX.cmd -DryRun.

Diagnostics
-----------
  %TEMP%\\cyclesrx-hip.log      shim log (CYCLESRX_HIP_LOG=2 — verbose)
  %TEMP%\\cyclesrx_verify.log   test render log
  variables: CYCLESRX_HIP_COMPAT=0|1, CYCLESRX_HIP_SERIALIZE=0|1,
             CYCLESRX_HIP_LOG=0|1|2, CYCLESRX_HIP_CC_SPOOF=0|1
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
            # PowerShell 5.1 reads a .ps1 without a BOM as ANSI and breaks on Cyrillic
            data = open(dst, "rb").read()
            if not data.startswith(codecs.BOM_UTF8):
                with open(dst, "wb") as f:
                    f.write(codecs.BOM_UTF8 + data)

    for src, dst in ((args.shim, "amdhip64_6.dll"), (args.kernel, "kernel_gfx803.fatbin.zst")):
        if not os.path.isfile(src):
            missing.append(src)
            continue
        shutil.copy2(src, os.path.join(files_dir, dst))

    # Kernel metadata (docs/12 §8). Missing metadata is a warning, not an error:
    # such a bundle installs, but the installer cannot verify the Blender version.
    if os.path.isfile(args.kernel):
        meta_src = args.kernel + ".meta.json"
        if os.path.isfile(meta_src):
            shutil.copy2(meta_src, os.path.join(files_dir, "kernel_gfx803.meta.json"))
        else:
            sys.stderr.write("warning: no kernel metadata %s — the bundle will be built "
                             "without the Blender version check\n" % meta_src)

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
