"""Long Cycles GUI soak on gfx803: timer-driven renders and memory measurement.

Run (GUI mode, without -b):

    blender.exe --factory-startup --python soak_gui.py -- --duration 480 --interval 5

The script enables the HIP device, switches the 3D viewport to Rendered and every
--interval minutes renders a frame to PNG. For each render a row is written to
the CSV: time, elapsed seconds, the process PrivateBytes and WorkingSet
(ctypes + psapi), the sample count, the result. When --duration minutes have
elapsed, Blender shuts down cleanly with exit code 0.

Options (only after '--'):
  --duration MIN   total run time (default 60)
  --interval MIN   pause between renders (default 5)
  --out DIR        where to write PNG and CSV (default %TEMP%\\cyclesrx-soak)
  --samples N      samples per frame (default 16)
  --width N        frame width (default 640)
  --height N       frame height (default 400)

No external modules: argparse, csv, ctypes, datetime, os, sys, time, traceback.
"""

import argparse
import csv
import ctypes
import datetime
import os
import sys
import time
import traceback

import bpy

# On Windows the Blender console may be cp866/cp1251 — do not let printing
# non-ASCII strings crash the soak with UnicodeEncodeError.
for _stream in (sys.stdout, sys.stderr):
    _reconfigure = getattr(_stream, "reconfigure", None)
    if _reconfigure is None:
        continue
    try:
        _reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

# In background mode there is no viewport, but the soak is meant as a GUI load.
if bpy.app.background:
    print("CYCLESRX_SOAK: FAIL GUI mode required (run without -b)")
    sys.stdout.flush()
    os._exit(2)


def local_now():
    """Current local time in ISO 8601 (with timezone)."""
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def script_argv():
    """Arguments after '--'; everything before it is a Blender argument."""
    if "--" in sys.argv:
        return sys.argv[sys.argv.index("--") + 1:]
    return []


def parse_args():
    parser = argparse.ArgumentParser(
        prog="soak_gui.py",
        description="CyclesRX: Cycles/HIP GUI soak with renders and memory measurement.",
    )
    parser.add_argument("--duration", type=float, default=60.0, metavar="MIN",
                        help="total run time, minutes (default 60)")
    parser.add_argument("--interval", type=float, default=5.0, metavar="MIN",
                        help="pause between renders, minutes (default 5)")
    parser.add_argument("--out", default=os.path.join(
                            os.environ.get("TEMP", "."), "cyclesrx-soak"),
                        metavar="DIR", help="directory for PNG and CSV")
    parser.add_argument("--samples", type=int, default=16, metavar="N",
                        help="samples per frame (default 16)")
    parser.add_argument("--width", type=int, default=640, metavar="N",
                        help="frame width (default 640)")
    parser.add_argument("--height", type=int, default=400, metavar="N",
                        help="frame height (default 400)")
    return parser.parse_args(script_argv())


try:
    ARGS = parse_args()
except SystemExit as ex:
    # argparse has already printed the error/help; close Blender with the same code.
    os._exit(ex.code if isinstance(ex.code, int) else 2)

if (ARGS.duration < 0 or ARGS.interval <= 0 or ARGS.samples < 1
        or ARGS.width < 16 or ARGS.height < 16):
    print("CYCLESRX_SOAK: FAIL invalid parameters (duration>=0, interval>0, "
          "samples>=1, width/height>=16)")
    os._exit(2)

# Soak state. Numbers and strings, so no extra entities are needed.
STATE = {
    "start": time.monotonic(),
    "configured": False,
    "errors": 0,
    "device": "",
    "out_dir": "",
    "csv_path": "",
    "csv": None,
    "writer": None,
    "render_no": 0,
    "ok": 0,
    "fail": 0,
    "rows": [],
}


class _PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    """PROCESS_MEMORY_COUNTERS_EX from psapi.h (x64)."""
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


class ProcessMemory:
    """PrivateBytes and WorkingSet of the current process via psapi.dll.

    PrivateUsage is exactly Private Bytes (the process commit charge).
    If psapi is unavailable, read() returns (0, 0) and the soak continues.
    """

    def __init__(self):
        self.ok = False
        if os.name != "nt":
            return
        try:
            self._psapi = ctypes.WinDLL("psapi.dll")
            self._kernel32 = ctypes.WinDLL("kernel32.dll")
            self._kernel32.GetCurrentProcess.restype = ctypes.c_void_p
            self._kernel32.GetCurrentProcess.argtypes = []
            self._psapi.GetProcessMemoryInfo.argtypes = [
                ctypes.c_void_p,
                ctypes.POINTER(_PROCESS_MEMORY_COUNTERS_EX),
                ctypes.c_ulong,
            ]
            self._psapi.GetProcessMemoryInfo.restype = ctypes.c_int
            self.ok = True
        except Exception as ex:  # noqa: BLE001
            print("CYCLESRX_SOAK: psapi unavailable: %s" % ex)

    def read(self):
        """Returns (PrivateBytes, WorkingSet) in bytes or (0, 0)."""
        if not self.ok:
            return (0, 0)
        try:
            pmc = _PROCESS_MEMORY_COUNTERS_EX()
            pmc.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS_EX)
            handle = self._kernel32.GetCurrentProcess()
            if not self._psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
                return (0, 0)
            return (int(pmc.PrivateUsage), int(pmc.WorkingSetSize))
        except Exception:  # noqa: BLE001
            return (0, 0)


MEM = ProcessMemory()


def cycles_prefs():
    """Cycles add-on preferences (as in selftest.py)."""
    addons = bpy.context.preferences.addons
    for key in ("cycles", "Cycles"):
        if key in addons:
            return addons[key].preferences
    for mod in addons:
        if mod.module.endswith("cycles"):
            return mod.preferences
    return None


def view3d_spaces():
    """All VIEW_3D spaces in all windows."""
    out = []
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                for space in area.spaces:
                    if space.type == "VIEW_3D":
                        out.append(space)
    return out


def force_rendered():
    """Switch all 3D viewports to Rendered; return the number of viewports."""
    count = 0
    for space in view3d_spaces():
        try:
            if space.shading.type != "RENDERED":
                space.shading.type = "RENDERED"
            count += 1
        except Exception:  # noqa: BLE001
            pass
    return count


def configure():
    """HIP + Cycles/GPU + Rendered. Returns (success, device name/reason)."""
    prefs = cycles_prefs()
    if prefs is None:
        return False, "no cycles add-on"

    try:
        prefs.compute_device_type = "HIP"
    except Exception as ex:  # noqa: BLE001
        return False, "compute_device_type=HIP: %s" % ex
    try:
        prefs.get_devices()
    except Exception:  # noqa: BLE001
        pass

    hip = [d for d in prefs.devices if d.type == "HIP"]
    if not hip:
        return False, "no HIP device in the Cycles list"
    for dev in prefs.devices:
        dev.use = (dev.type == "HIP")
    try:
        prefs.denoiser = "OPENIMAGEDENOISE"
    except Exception:  # noqa: BLE001
        pass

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
    scene.render.filepath = os.path.join(ARGS.out, "soak_0001.png")

    if force_rendered() == 0:
        return False, "no 3D viewport found for Rendered"
    return True, hip[0].name


def open_csv(path):
    """New CSV per run: the old file is overwritten."""
    f = open(path, "w", newline="", encoding="utf-8-sig")
    writer = csv.writer(f)
    writer.writerow(["time", "elapsed_s", "private_bytes",
                     "working_set_bytes", "samples", "result"])
    f.flush()
    return f, writer


def flat(text):
    """Strip newlines from the error text (a single CSV row)."""
    return str(text).replace("\r", " ").replace("\n", " ")


def do_render():
    """One render + a CSV row. Render errors do not stop the soak."""
    scene = bpy.context.scene
    STATE["render_no"] += 1
    num = STATE["render_no"]
    png = os.path.join(STATE["out_dir"], "soak_%04d.png" % num)
    scene.render.filepath = png
    scene.cycles.samples = ARGS.samples

    started = time.monotonic()
    result = "ok"
    try:
        bpy.ops.render.render(write_still=True)
    except Exception as ex:  # noqa: BLE001
        result = "fail: " + flat(ex)
    else:
        if not os.path.isfile(png):
            result = "fail: PNG not written"
        else:
            size = os.path.getsize(png)
            if size < 1024:
                result = "fail: PNG %d bytes" % size
    took = time.monotonic() - started

    # The render may have switched the area to Render Result — switch back to Rendered.
    force_rendered()
    try:
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
    except Exception:  # noqa: BLE001
        pass

    private, working = MEM.read()
    row = [
        local_now(),
        int(time.monotonic() - STATE["start"]),
        private,
        working,
        int(scene.cycles.samples),
        result,
    ]
    try:
        STATE["writer"].writerow(row)
        STATE["csv"].flush()
    except Exception as ex:  # noqa: BLE001
        fatal("could not write CSV: %s" % ex)
    STATE["rows"].append(row)

    if result.startswith("ok"):
        STATE["ok"] += 1
    else:
        STATE["fail"] += 1

    print("CYCLESRX_SOAK: render %d: %s, %.1f s, private=%.1f MB, ws=%.1f MB"
          % (num, result, took, private / 1048576.0, working / 1048576.0))
    sys.stdout.flush()
    return result


def memory_drift():
    """PrivateBytes drift over the CSV rows, excluding the first render (warmup).

    Returns (base_row, last_row, base_render_number, delta_MB, MB/h)
    or None if there is not enough data.
    """
    rows = STATE["rows"]
    if len(rows) < 2:
        return None
    base_index = 1 if len(rows) >= 3 else 0
    base = rows[base_index]
    last = rows[-1]
    if base[2] <= 0 or last[2] <= 0:
        return None
    hours = (last[1] - base[1]) / 3600.0
    if hours <= 0:
        return None
    delta_mb = (last[2] - base[2]) / 1048576.0
    return base, last, base_index + 1, delta_mb, delta_mb / hours


def finish():
    """Summary and a clean exit with code 0."""
    total_min = (time.monotonic() - STATE["start"]) / 60.0
    print("CYCLESRX_SOAK: DONE renders=%d ok=%d fail=%d in %.1f min, CSV: %s"
          % (STATE["render_no"], STATE["ok"], STATE["fail"], total_min,
             STATE["csv_path"]))
    drift = memory_drift()
    if drift:
        base, last, base_no, delta_mb, mb_per_hour = drift
        print("CYCLESRX_SOAK: memory PrivateBytes %.1f -> %.1f MB, "
              "drift %+.2f MB (%+.2f MB/h, counted from render %d)"
              % (base[2] / 1048576.0, last[2] / 1048576.0, delta_mb,
                 mb_per_hour, base_no))
    else:
        print("CYCLESRX_SOAK: memory: not enough data to estimate drift")
    print("CYCLESRX_SOAK: RESULT: DONE renders=%d ok=%d fail=%d"
          % (STATE["render_no"], STATE["ok"], STATE["fail"]))
    sys.stdout.flush()

    if STATE["csv"] is not None:
        try:
            STATE["csv"].close()
        except Exception:  # noqa: BLE001
            pass
    try:
        bpy.ops.wm.quit_blender()
    except Exception:  # noqa: BLE001
        pass
    # Guarantee exit code 0: even if the Blender clean shutdown did not work.
    os._exit(0)


def fatal(message, code=3):
    """Fatal error: close the CSV and exit with a non-zero code."""
    print("CYCLESRX_SOAK: FAIL " + message)
    sys.stdout.flush()
    sys.stderr.flush()
    if STATE.get("csv") is not None:
        try:
            STATE["csv"].close()
        except Exception:  # noqa: BLE001
            pass
    # os._exit, not quit_blender: the return code must be non-zero.
    os._exit(code)


def tick_impl():
    if not STATE["configured"]:
        ok, info = configure()
        if not ok:
            fatal("configuration: " + info)
        STATE["configured"] = True
        STATE["device"] = info
        try:
            STATE["out_dir"] = os.path.abspath(ARGS.out)
            os.makedirs(STATE["out_dir"], exist_ok=True)
        except Exception as ex:  # noqa: BLE001
            fatal("output directory: %s" % ex)
        STATE["csv_path"] = os.path.join(STATE["out_dir"], "soak_gui.csv")
        try:
            STATE["csv"], STATE["writer"] = open_csv(STATE["csv_path"])
        except Exception as ex:  # noqa: BLE001
            fatal("CSV: %s" % ex)
        force_rendered()
        print("CYCLESRX_SOAK: start: device=%s, %dx%d, %d spp, "
              "interval %.1f min, duration %.1f min"
              % (info, ARGS.width, ARGS.height, ARGS.samples,
                 ARGS.interval, ARGS.duration))
        print("CYCLESRX_SOAK: CSV: %s" % STATE["csv_path"])
        sys.stdout.flush()
        # A short pause so the GUI and HIP have time to initialize.
        return 3.0

    force_rendered()
    elapsed = time.monotonic() - STATE["start"]
    if elapsed >= ARGS.duration * 60.0:
        return finish()

    do_render()
    # The next render is interval minutes after the current one finishes.
    return max(1.0, ARGS.interval * 60.0)


def tick():
    """Timer wrapper: a single error must not kill a multi-hour soak."""
    try:
        interval = tick_impl()
        STATE["errors"] = 0
        return interval
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        STATE["errors"] += 1
        print("CYCLESRX_SOAK: timer error (%d)" % STATE["errors"])
        sys.stdout.flush()
        if STATE["errors"] >= 3:
            fatal("three timer errors in a row")
        return max(1.0, ARGS.interval * 60.0)


# First tick in one second: Blender needs time to open the window and viewport.
bpy.app.timers.register(tick, first_interval=1.0)
