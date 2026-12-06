#!/usr/bin/env python3
"""Assemble the distributable CyclesRX kit (the dist/CyclesRX folder).

Copies the installer, the self-test, the retry wrapper and the two payload
files (the HIP shim and the precompiled gfx803 kernel). Users run
`dist\\CyclesRX\\Install-CyclesRX.cmd`.

  python package.py
  python package.py --kernel path.zst --shim path.dll --out dist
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

README = r"""CyclesRX - Cycles on old Radeon cards (gfx803 / Polaris) in Blender
================================================================

What this is
------------
This kit adds GPU rendering to Cycles inside an installed Blender for AMD GCN
4th gen cards (RX 470/480/570/580/590, R9 Fury/Nano). AMD removed gfx803 from
ROCm (4.5) and LLVM (18), but the HIP 5.7 runtime that ships with the Adrenalin
driver still executes gfx803 code objects. That is the whole trick.

What is inside
--------------
  amdhip64_6.dll              shim between HIP 6 (what Cycles in Blender 5.x
                              loads) and the driver's HIP 5.7 runtime. It fixes
                              up the compute capability for gfx80x, the driver
                              version, the hipDeviceProp_t layout, and enables
                              compatibility mode (sync copies + polling).
  kernel_gfx803.fatbin.zst    the Cycles kernel precompiled for gfx803. The
                              Windows build of Blender cannot JIT kernels, so
                              without this file GPU rendering will not start.

Install
-------
  1. Run Install-CyclesRX.cmd (double click).
  2. If Blender is not found automatically, pass the folder:
       Install-CyclesRX.cmd -Blender "C:\Program Files\Blender Foundation\Blender 5.3"
  3. The installer copies two files, runs a test render on the GPU and reports
     how many attempts it took.

What is NOT modified
--------------------
  blender.exe and the rest of the Blender installation are left alone. Only
  these files are added:
    <Blender>\amdhip64_6.dll
    <Blender>\<version>\scripts\addons_core\cycles\lib\kernel_gfx803.fatbin.zst
  The inventory and backups live in <Blender>\.cyclesrx\manifest.json.
  Full rollback: Install-CyclesRX.cmd -Revert (or -Revert -Blender <path>).

Using it
--------
  * In Blender: Preferences -> System -> Cycles Render Devices -> HIP;
    the card ("AMD Radeon RX 580 ...") should show up in the list.
    Then Render Properties -> Device = GPU Compute.
  * Viewport: Viewport Shading = Rendered. This goes through the normal Cycles
    device; if GPU/GL interop is unavailable the frame is copied back.
  * Compositor, denoising (OIDN on CPU), passes, textures, volumes, hair,
    motion blur, subdivision, shadow catcher and light tree all work as usual.

Driver limitation (important)
-----------------------------
The driver HIP 5.7 runtime on gfx803 crashes inside amdhip64.dll in roughly
half of all process runs (a race in its completion path). This is a driver
bug, not Cycles.
  * background renders: use Render-Retry.cmd; it restarts the process until
    the output file appears (crashes are early, so little work is lost);
  * interactive use: if Blender dies, start it again;
  * current state check: Install-CyclesRX.cmd -DryRun.

Diagnostics
-----------
  %TEMP%\cyclesrx-hip.log      shim log (CYCLESRX_HIP_LOG=2 for detail)
  %TEMP%\cyclesrx_verify.log   test render log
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
            # PowerShell 5.1 reads a BOM-less .ps1 as ANSI and can choke on
            # non-ASCII text; keep the BOM in the packaged copies.
            data = open(dst, "rb").read()
            if not data.startswith(codecs.BOM_UTF8):
                with open(dst, "wb") as f:
                    f.write(codecs.BOM_UTF8 + data)

    for src, dst in ((args.shim, "amdhip64_6.dll"), (args.kernel, "kernel_gfx803.fatbin.zst")):
        if not os.path.isfile(src):
            missing.append(src)
            continue
        shutil.copy2(src, os.path.join(files_dir, dst))

    with open(os.path.join(dist, "README.txt"), "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(README)

    if missing:
        sys.stderr.write("missing files:\n  " + "\n  ".join(missing) + "\n")
        return 1

    total = 0
    for dp, dn, fn in os.walk(dist):
        for f in fn:
            total += os.path.getsize(os.path.join(dp, f))
    print("kit assembled: %s (%.1f MB)" % (dist, total / 1e6))
    for dp, dn, fn in os.walk(dist):
        for f in sorted(fn):
            p = os.path.join(dp, f)
            print("  %-40s %8.1f KB" % (os.path.relpath(p, dist), os.path.getsize(p) / 1024.0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
