#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Repeated runs of the minimal reproducer (tools/cyclesrx/repro/repro_prefix.exe).

One process takes ~1.5 s, so 40-60 runs give a confidence interval of
+-10-13 p.p., which is much better than 8-16 full Blender renders.

Examples:
  python tools/cyclesrx/repro_run.py --runs 40
  python tools/cyclesrx/repro_run.py --runs 40 --flags "--extra=20"
  python tools/cyclesrx/repro_run.py --runs 40 --flags "--extra=24"
  python tools/cyclesrx/repro_run.py --runs 40 --env HIP_LAUNCH_BLOCKING=1
  python tools/cyclesrx/repro_run.py --runs 40 --flags "--retry=3"
"""

import argparse
import json
import os
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
EXE = os.path.join(HERE, "repro", "repro_prefix.exe")
ELF = os.path.join(ROOT, "build", "tmp", "kernel_gfx803_elf.fatbin")

AV = 0xC0000005
AV_SIGNED = AV - (1 << 32)


def classify(rc):
    if rc == 0:
        return "ok"
    if rc in (AV_SIGNED, AV):
        return "av"
    return "other:0x%08X" % (rc & 0xFFFFFFFF)


def wilson(k, n):
    """95% Wilson interval for a proportion."""
    if n == 0:
        return (0.0, 0.0)
    z = 1.96
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return ((c - r) / d * 100.0, (c + r) / d * 100.0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=40)
    ap.add_argument("--flags", default="", help="extra reproducer arguments")
    ap.add_argument("--env", action="append", default=[], help="NAME=value")
    ap.add_argument("--elf", default=ELF)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    if not os.path.exists(EXE):
        print("missing %s, build it with tools/cyclesrx/repro/build_repro.bat" % EXE)
        return 2

    env = dict(os.environ)
    env["CYCLESRX_HIP_LOG"] = "0"
    for kv in args.env:
        k, _, v = kv.partition("=")
        env[k.strip()] = v.strip()

    cmd = [EXE, "--elf=" + args.elf] + args.flags.split()
    counts = {}
    codes = []
    outputs = []
    for i in range(args.runs):
        p = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=180)
        k = classify(p.returncode)
        counts[k] = counts.get(k, 0) + 1
        codes.append(p.returncode)
        if k != "ok":
            outputs.append((i + 1, k, (p.stdout or "").strip().splitlines()[-2:]))

    ok = counts.get("ok", 0)
    lo, hi = wilson(ok, args.runs)
    print("command: %s" % " ".join(cmd))
    if args.env:
        print("env: %s" % " ".join(args.env))
    print("total: ok=%d of %d (%.0f%%), 95%% CI %.0f-%.0f%%" % (ok, args.runs,
                                                              100.0 * ok / args.runs, lo, hi))
    for k, v in sorted(counts.items()):
        print("  %-14s %d" % (k, v))
    for i, k, tail in outputs[:6]:
        print("  crash #%d (%s): %s" % (i, k, " | ".join(tail)))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump({"cmd": cmd, "env": args.env, "runs": args.runs,
                       "counts": counts, "codes": codes}, f, ensure_ascii=False, indent=1)
    return 0 if ok == args.runs else 0


if __name__ == "__main__":
    sys.exit(main())
