#!/usr/bin/env python3
"""CyclesRX: long soak without a GUI (`blender -b --python soak_headless.py`).

One Blender process lives for `--duration` minutes and renders a frame on
HIP every `--interval` minutes. It writes CSV rows (time, private/working
set, render duration, result) and at the end prints the memory drift and
how many `release()` calls the shim skipped, from `%TEMP%\\cyclesrx-hook.status`.

Why: the GUI soak (`soak_gui.py`) needs a working WGL, and on this machine the
context opens with `WGL_ARB_extensions_string` errors and timers do not run.
We run the long session in the background instead: same Cycles/HIP path,
same shim, no window.

  blender.exe -b --factory-startup --python soak_headless.py -- \
      --duration 480 --interval 5 --out C:\\...\\bench\\soak
"""

import csv
import ctypes
import os
import sys
import time
import traceback
from ctypes import wintypes


def script_argv():
    if "--" in sys.argv:
        return sys.argv[sys.argv.index("--") + 1:]
    return []


def parse_args():
    import argparse

    p = argparse.ArgumentParser(prog="soak_headless.py")
    p.add_argument("--duration", type=float, default=480.0, metavar="MIN")
    p.add_argument("--interval", type=float, default=5.0, metavar="MIN")
    p.add_argument("--out", default=os.path.join(os.environ.get("TEMP", "."), "cyclesrx-soak"))
    p.add_argument("--samples", type=int, default=16)
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--height", type=int, default=400)
    return p.parse_args(script_argv())


ARGS = parse_args()

try:
    import bpy
except ImportError:
    sys.stderr.write("soak_headless.py must be run inside Blender\n")
    raise SystemExit(2)


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
                ("PrivateUsage", ctypes.c_size_t)]


def memory():
    """Return (private_bytes, working_set_bytes) for this process."""
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p,
                                               wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        if psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(counters),
                                      counters.cb):
            return int(counters.PrivateUsage), int(counters.WorkingSetSize)
    except Exception:  # noqa: BLE001
        pass
    return 0, 0


def status_skipped():
    """Count of `release()` calls the shim skipped, from its status file."""
    path = os.path.join(os.environ.get("TEMP", ""), "cyclesrx-hook.status")
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for part in f.read().split():
                if part.startswith("skipped="):
                    return int(part.split("=", 1)[1])
    except OSError:
        pass
    return None


def configure():
    """Set up HIP + Cycles/GPU, or CPU when CYCLESRX_SOAK_CPU=1."""
    scene = bpy.context.scene
    if os.environ.get("CYCLESRX_SOAK_CPU") == "1":
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = ARGS.samples
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.use_denoising = True
        scene.render.resolution_x = ARGS.width
        scene.render.resolution_y = ARGS.height
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        return "CPU (control run)"

    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "HIP"
    prefs.get_devices()
    hip = [d for d in prefs.devices if d.type == "HIP"]
    if not hip:
        raise RuntimeError("no HIP device in Cycles")
    for dev in prefs.devices:
        dev.use = (dev.type == "HIP")
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    scene.cycles.samples = ARGS.samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.use_denoising = True
    scene.render.resolution_x = ARGS.width
    scene.render.resolution_y = ARGS.height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    return hip[0].name


def main():
    out_dir = os.path.abspath(ARGS.out)
    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "soak_headless.csv")
    device = configure()
    print("CYCLESRX_SOAK: start: device=%s, %dx%d, %d spp, interval %.1f min, "
          "duration %.1f min" % (device, ARGS.width, ARGS.height, ARGS.samples,
                                     ARGS.interval, ARGS.duration))
    print("CYCLESRX_SOAK: CSV: %s" % csv_path)
    sys.stdout.flush()

    started = time.monotonic()
    rows = []
    ok = fail = 0
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["time", "elapsed_s", "private_bytes", "working_set_bytes",
                         "render_s", "result"])
        f.flush()
        num = 0
        while time.monotonic() - started < ARGS.duration * 60.0:
            num += 1
            png = os.path.join(out_dir, "soak_%04d.png" % num)
            bpy.context.scene.render.filepath = png
            t0 = time.monotonic()
            result = "ok"
            try:
                bpy.ops.render.render(write_still=True)
            except Exception as ex:  # noqa: BLE001
                result = "fail: " + str(ex).replace("\n", " ")[:200]
            took = time.monotonic() - t0
            if result == "ok" and (not os.path.isfile(png) or os.path.getsize(png) < 1024):
                result = "fail: PNG not written"
            private, working = memory()
            row = [time.strftime("%H:%M:%S"), int(time.monotonic() - started),
                   private, working, round(took, 2), result]
            writer.writerow(row)
            f.flush()
            rows.append(row)
            if result == "ok":
                ok += 1
            else:
                fail += 1
            print("CYCLESRX_SOAK: render %d: %s, %.1f s, private=%.1f MB"
                  % (num, result, took, private / 1048576.0))
            sys.stdout.flush()
            left = ARGS.interval * 60.0 - took
            if left > 0:
                time.sleep(left)

    total_min = (time.monotonic() - started) / 60.0
    drift = ""
    if len(rows) >= 3:
        base, last = rows[1], rows[-1]
        hours = (last[1] - base[1]) / 3600.0
        if hours > 0 and base[2] > 0:
            delta_mb = (last[2] - base[2]) / 1048576.0
            drift = ("private %.1f -> %.1f MB, drift %+.2f MB (%+.2f MB/h)"
                     % (base[2] / 1048576.0, last[2] / 1048576.0, delta_mb,
                        delta_mb / hours))
    skipped = None if os.environ.get("CYCLESRX_SOAK_CPU") == "1" else status_skipped()
    print("CYCLESRX_SOAK: DONE renders=%d ok=%d fail=%d in %.1f min" % (num, ok, fail, total_min))
    if drift:
        print("CYCLESRX_SOAK: memory: " + drift)
    if skipped is not None:
        print("CYCLESRX_SOAK: skipped release(): %d" % skipped)
    print("CYCLESRX_SOAK: RESULT: DONE renders=%d ok=%d fail=%d skipped=%s"
          % (num, ok, fail, "-" if skipped is None else skipped))
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        os._exit(3)
