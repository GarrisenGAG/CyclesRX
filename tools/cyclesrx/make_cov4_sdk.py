#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Prepares a copy of the HIP SDK in which the bitcode is built for COV4.

Why: the driver HIP 5.7 on gfx803 breaks on COV5 code objects: kernels whose
metadata has COV5 hidden arguments crash the driver in
`amdhip64+0x3A8D72` (`release()` on a corrupted pointer). Verified with a
minimal example: a COV5 kernel with hidden arguments gives 7/8 crashes, the same
kernel in COV4 (7 hidden arguments instead of 15, kernarg 80 instead of 280)
gives 8/8 successes.

Problem: `clang++ -mcode-object-version=4` does not work because
`amdgcn\\bitcode\\*.bc` in the SDK is built with the module flag `amdgpu_code_object_version =
500` (COV5) and the linker refuses to mix versions.

Solution: copy `amdgcn/bitcode` to a separate directory, change the flag
500 -> 400 in each .bc through llvm-dis/llvm-as, and make a "fake" SDK root:
`amdgcn` is ours, `bin`/`include`/`lib` are junctions to the real SDK. Then the
build runs with `CYCLESRX_HIP_SDK=<this directory>` and `--code-object-version=4`.

Example:
  python tools/cyclesrx/make_cov4_sdk.py
  set CYCLESRX_HIP_SDK=C:\\...\\build\\tmp\\rocm57_cov4
  python tools/cyclesrx/build_kernel.py --blender "C:\\...\\Blender" ^
         --out build\\tmp\\kernel_gfx803_cov4.fatbin.zst --code-object-version=4
"""

import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_SDK = r"C:\Program Files\AMD\ROCm\5.7"


def run(cmd):
    # Output of Windows tools may be in CP866/OEM, so decode tolerantly:
    # otherwise subprocess fails with UnicodeDecodeError when printing stderr.
    return subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sdk", default=DEFAULT_SDK, help="the real HIP SDK")
    ap.add_argument("--out", default=os.path.join(ROOT, "build", "tmp", "rocm57_cov4"))
    args = ap.parse_args()

    sdk = args.sdk
    out = os.path.abspath(args.out)
    llvm_dis = os.path.join(sdk, "bin", "llvm-dis.exe")
    llvm_as = os.path.join(sdk, "bin", "llvm-as.exe")
    for tool in (llvm_dis, llvm_as):
        if not os.path.isfile(tool):
            print("missing %s" % tool)
            return 2

    src_bc = os.path.join(sdk, "amdgcn", "bitcode")
    dst_bc = os.path.join(out, "amdgcn", "bitcode")
    if os.path.isdir(dst_bc):
        shutil.rmtree(dst_bc)
    os.makedirs(os.path.dirname(dst_bc), exist_ok=True)
    shutil.copytree(src_bc, dst_bc)

    patched = 0
    skipped = 0
    for name in sorted(os.listdir(dst_bc)):
        if not name.endswith(".bc"):
            continue
        path = os.path.join(dst_bc, name)
        ll = path + ".ll"
        r = run([llvm_dis, path, "-o", ll])
        if r.returncode != 0:
            skipped += 1
            continue
        text = open(ll, "r", encoding="utf-8", errors="replace").read()
        if '!"amdgpu_code_object_version", i32 500' not in text:
            os.remove(ll)
            skipped += 1
            continue
        text = text.replace('!"amdgpu_code_object_version", i32 500',
                            '!"amdgpu_code_object_version", i32 400')
        open(ll, "w", encoding="utf-8").write(text)
        r = run([llvm_as, ll, "-o", path])
        os.remove(ll)
        if r.returncode != 0:
            print("  failed to convert back to bitcode: %s (%s)" % (name, r.stderr.strip()[:120]))
            skipped += 1
            continue
        patched += 1

    print("bitcode: patched %d, skipped %d" % (patched, skipped))

    # junctions to the real SDK (Windows): bin, include, lib
    for sub in ("bin", "include", "lib"):
        link = os.path.join(out, sub)
        target = os.path.join(sdk, sub)
        if os.path.exists(link) or os.path.islink(link):
            run(["cmd", "/c", "rmdir", link])
        r = run(["cmd", "/c", "mklink", "/J", link, target])
        if r.returncode != 0:
            # fallback through PowerShell
            ps = ("New-Item -ItemType Junction -Path '%s' -Target '%s' | Out-Null"
                  % (link.replace("'", "''"), target.replace("'", "''")))
            r = run(["powershell", "-NoProfile", "-Command", ps])
            if r.returncode != 0:
                print("  junction %s not created: %s" % (sub, r.stderr.strip()[:120]))

    print("done: %s" % out)
    print("next: set CYCLESRX_HIP_SDK=%s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
