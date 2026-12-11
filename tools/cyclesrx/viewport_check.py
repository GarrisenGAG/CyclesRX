"""Check the interactive Cycles viewport on the GPU (runs in GUI mode).

    blender.exe --factory-startup --python viewport_check.py

The script enables the HIP device, switches the 3D viewport to Rendered (that is
the Cycles viewport render), waits a few seconds, takes a screenshot of the window
and quits Blender. Before the screenshot it closes the startup splash: it walks
all top-level windows of the process and sends them Esc, repeating up to 5 times.
The OK line carries `splash=0/1`: 1 — the splash could not be closed, the
screenshot was saved as is.

Prints `CYCLESRX_VIEWPORT: OK ...` / `FAIL ...`.

Variables: CYCLESRX_VIEWPORT_SHOT — screenshot path, CYCLESRX_VIEWPORT_WAIT —
how many seconds to wait for the render (8 by default).
"""

import ctypes
import os
import time

import bpy

OUT = os.environ.get("CYCLESRX_VIEWPORT_SHOT") or os.path.join(
    os.environ.get("TEMP", "."), "cyclesrx_viewport.png")
WAIT = float(os.environ.get("CYCLESRX_VIEWPORT_WAIT", "8"))

# Win32: closing the splash.
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
VK_ESCAPE = 0x1B
GW_ENABLEDPOPUP = 6
SPLASH_ATTEMPTS = 5       # Esc attempts before giving up
SPLASH_WAIT = 0.4         # pause between attempts, s (0.3-0.5)
SPLASH_DIFF = 0.02        # mean frame brightness difference threshold
PROBE = OUT + ".splash.png"   # probe frame to check that the splash is gone

_WIN32 = {}


def _win32():
    """user32 with explicit prototypes.

    On x64 HWND is a 64-bit pointer; without argtypes/restype ctypes would
    truncate it to int and PostMessageW would go to the wrong window.
    """
    if _WIN32:
        return _WIN32
    from ctypes import wintypes

    u32 = ctypes.windll.user32
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    u32.EnumWindows.argtypes = [enum_proc, wintypes.LPARAM]
    u32.EnumWindows.restype = wintypes.BOOL
    u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u32.GetWindowThreadProcessId.restype = wintypes.DWORD
    u32.GetLastActivePopup.argtypes = [wintypes.HWND]
    u32.GetLastActivePopup.restype = wintypes.HWND
    u32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    u32.GetWindow.restype = wintypes.HWND
    u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u32.PostMessageW.restype = wintypes.BOOL
    u32.IsWindowVisible.argtypes = [wintypes.HWND]
    u32.IsWindowVisible.restype = wintypes.BOOL
    u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u32.GetWindowRect.restype = wintypes.BOOL
    u32.GetForegroundWindow.restype = wintypes.HWND
    u32.SetForegroundWindow.argtypes = [wintypes.HWND]
    u32.SetForegroundWindow.restype = wintypes.BOOL
    u32.SetFocus.argtypes = [wintypes.HWND]
    u32.SetFocus.restype = wintypes.HWND
    u32.BringWindowToTop.argtypes = [wintypes.HWND]
    u32.BringWindowToTop.restype = wintypes.BOOL
    u32.IsIconic.argtypes = [wintypes.HWND]
    u32.IsIconic.restype = wintypes.BOOL
    u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u32.ShowWindow.restype = wintypes.BOOL
    u32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    u32.AttachThreadInput.restype = wintypes.BOOL

    # SendInput: a real key for GHOST 5.x, which listens to Raw Input.
    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD),
                    ("wScan", wintypes.WORD),
                    ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.c_void_p)]

    class INPUTUNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_ubyte * 32)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", INPUTUNION)]

    u32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    u32.SendInput.restype = wintypes.UINT
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    _WIN32.update(u32=u32, wintypes=wintypes, enum_proc=enum_proc,
                  input_type=INPUT, kernel32=kernel32)
    return _WIN32


def _enum_process_windows():
    """All top-level windows of the Blender process plus their popup windows.

    EnumChildWindows is not needed: the splash is not a child window. But just
    in case we add GetLastActivePopup and GetWindow(GW_ENABLEDPOPUP): in some
    builds the splash may be a separate owned popup of the main window.
    """
    win = _win32()
    u32, wintypes = win["u32"], win["wintypes"]
    pid = os.getpid()
    handles = []

    def add(hwnd):
        if not hwnd or hwnd in handles:
            return
        wnd_pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(wnd_pid))
        if wnd_pid.value == pid:
            handles.append(hwnd)

    def callback(hwnd, _lparam):
        add(hwnd)
        add(u32.GetLastActivePopup(hwnd))
        add(u32.GetWindow(hwnd, GW_ENABLEDPOPUP))
        return True

    u32.EnumWindows(win["enum_proc"](callback), 0)
    return handles


def _visible_windows():
    """[(HWND, area)] of the process's visible top-level windows (tiny ones are skipped)."""
    win = _win32()
    u32, wintypes = win["u32"], win["wintypes"]
    out = []
    for hwnd in _enum_process_windows():
        if not u32.IsWindowVisible(hwnd):
            continue
        rect = wintypes.RECT()
        if not u32.GetWindowRect(hwnd, ctypes.byref(rect)):
            continue
        w = rect.right - rect.left
        h = rect.bottom - rect.top
        if w < 100 or h < 100:
            continue
        out.append((hwnd, w * h))
    return out


def _extra_window_open():
    """True if the process has an extra visible window (splash as a separate window)."""
    return len(_visible_windows()) > 1


def _main_window():
    """The largest visible window of the process — Blender's main window."""
    wins = _visible_windows()
    if not wins:
        return None
    return max(wins, key=lambda item: item[1])[0]


def _force_foreground(hwnd):
    """Bring the Blender window to the foreground (SendInput sends the key to the active window)."""
    win = _win32()
    u32 = win["u32"]
    if u32.GetForegroundWindow() == hwnd:
        return True
    if u32.IsIconic(hwnd):
        u32.ShowWindow(hwnd, 9)  # SW_RESTORE
    fg = u32.GetForegroundWindow()
    cur_tid = win["kernel32"].GetCurrentThreadId()
    fg_tid = u32.GetWindowThreadProcessId(fg, None) if fg else 0
    attached = False
    if fg_tid and fg_tid != cur_tid:
        # Work around the SetForegroundWindow restriction: attach to the thread
        # of the currently active window while the focus is being moved.
        attached = bool(u32.AttachThreadInput(cur_tid, fg_tid, True))
    try:
        u32.BringWindowToTop(hwnd)
        u32.SetForegroundWindow(hwnd)
        u32.SetFocus(hwnd)
    finally:
        if attached:
            u32.AttachThreadInput(cur_tid, fg_tid, False)
    return u32.GetForegroundWindow() == hwnd


def _send_escape_input(hwnd):
    """A real Esc via SendInput; True — both events were accepted.

    GHOST in Blender 5.x handles the keyboard through Raw Input (WM_INPUT)
    and ignores WM_KEYDOWN/WM_KEYUP. A single PostMessage is therefore not
    enough: we duplicate Esc with real input to the active window.
    """
    if hwnd is None or not _force_foreground(hwnd):
        return False
    win = _win32()
    u32, input_type = win["u32"], win["input_type"]
    events = (input_type * 2)()
    for i, flags in ((0, 0), (1, 0x0002)):  # 0x0002 — KEYEVENTF_KEYUP
        events[i].type = 1  # INPUT_KEYBOARD
        events[i].u.ki.wVk = VK_ESCAPE
        events[i].u.ki.wScan = 0
        events[i].u.ki.dwFlags = flags
        events[i].u.ki.time = 0
        events[i].u.ki.dwExtraInfo = None
    return u32.SendInput(2, events, ctypes.sizeof(input_type)) == 2


def _post_escape(hwnd):
    """Esc (key down and key up) to a specific window."""
    u32 = _win32()["u32"]
    # Blender's GHOST parses VK_ESCAPE from wParam; lParam is not needed for Esc.
    u32.PostMessageW(hwnd, WM_KEYDOWN, VK_ESCAPE, 0)
    u32.PostMessageW(hwnd, WM_KEYUP, VK_ESCAPE, 0)


def _probe_shot(path):
    """Probe screenshot of the viewport to a file: check whether the splash is gone.

    We use bpy.ops.screen.screenshot_area. In a timer the context has no
    active area, so we supply the 3D viewport through temp_override.
    If the operator is unavailable or fails — we fall back to screen.screenshot
    (a shot of the whole window).
    """
    try:
        win, area, _space = find_view3d()
    except Exception as ex:  # noqa: BLE001
        print("CYCLESRX_VIEWPORT: could not find a viewport for the probe: %s" % ex)
        win, area = None, None
    try:
        op = getattr(bpy.ops.screen, "screenshot_area", None)
        if op is not None and win is not None and area is not None:
            region = None
            for reg in area.regions:
                if reg.type == "WINDOW":
                    region = reg
                    break
            kwargs = {"window": win, "screen": win.screen, "area": area}
            if region is not None:
                kwargs["region"] = region
            with bpy.context.temp_override(**kwargs):
                op(filepath=path)
            if os.path.isfile(path):
                return True
    except Exception as ex:  # noqa: BLE001
        print("CYCLESRX_VIEWPORT: screenshot_area (probe) failed: %s" % ex)
    try:
        bpy.ops.screen.screenshot(filepath=path)
        return os.path.isfile(path)
    except Exception as ex:  # noqa: BLE001
        print("CYCLESRX_VIEWPORT: screenshot (probe) failed: %s" % ex)
    return False


def _probe_signature():
    """Probe frame and its downscaled brightness signature (64x64)."""
    try:
        if not _probe_shot(PROBE):
            return None
    except Exception as ex:  # noqa: BLE001
        print("CYCLESRX_VIEWPORT: frame probe failed: %s" % ex)
        return None
    img = None
    try:
        img = bpy.data.images.load(PROBE, check_existing=False)
        img.scale(64, 64)
        px = img.pixels[:]
        # RGBA -> brightness; row order does not matter, as long as it is consistent.
        return [px[i] * 0.3 + px[i + 1] * 0.6 + px[i + 2] * 0.1
                for i in range(0, len(px), 4)]
    except Exception as ex:  # noqa: BLE001
        print("CYCLESRX_VIEWPORT: failed to compare frames: %s" % ex)
        return None
    finally:
        if img is not None:
            try:
                bpy.data.images.remove(img)
            except Exception:
                pass


def _frames_differ(before, after):
    """True/False — whether the frames differ noticeably; None — cannot compare."""
    if not before or not after or len(before) != len(after):
        return None
    total = 0.0
    changed = 0
    for x, y in zip(before, after):
        diff = abs(x - y)
        total += diff
        if diff > 0.12:
            changed += 1
    n = len(before)
    # Both signs at once: the splash is a large static region, while render noise
    # between frames produces only small scattered changes.
    return (total / n > SPLASH_DIFF) and (changed / n > 0.08)


def _remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        pass


state = {
    "t0": time.time(),
    "shot": False,
    "configured": False,
    "splash_tries": 0,     # how many Esc attempts have been sent
    "splash_base": None,   # frame signature before the first attempt
    "splash_last": None,   # signature of the last probe frame
    "splash": 0,           # 1 if the splash could not be closed
}


def close_splash():
    """One iteration of splash closing; called from the timer.

    Returns SPLASH_WAIT if another attempt is needed, and None once the decision
    is made (state["splash"] = 0/1).

    Why one attempt per tick: PostMessageW/SendInput only put Esc into the
    thread queue, and Blender drains it in the main loop. Sleeping inside the
    timer is pointless — while we sleep, the queue is not processed.

    In Blender 5.x the splash is drawn as a popup inside the main window, so
    closure is verified by probe frames; a separate popup window is a fallback
    signal for builds where the splash really is a separate window.
    """
    try:
        if state["splash_tries"] == 0:
            # The frame before the first Esc is the baseline for the before/after comparison.
            state["splash_base"] = _probe_signature()
        else:
            # SPLASH_WAIT has already elapsed in the main loop — record the state.
            state["splash_last"] = _probe_signature()

        if state["splash_tries"] >= SPLASH_ATTEMPTS:
            diff = _frames_differ(state["splash_base"], state["splash_last"])
            if diff is None:
                # Frame comparison failed; all that is left is to check for a separate window.
                state["splash"] = 1 if _extra_window_open() else 0
            else:
                state["splash"] = 0 if diff else 1
            if state["splash"]:
                print("CYCLESRX_VIEWPORT: splash did not close after %d attempts" % SPLASH_ATTEMPTS)
            else:
                print("CYCLESRX_VIEWPORT: splash closed (Esc sent %d times)"
                      % state["splash_tries"])
            return None

        handles = _enum_process_windows()
        if not handles:
            print("CYCLESRX_VIEWPORT: no process windows found, leaving the splash alone")
            state["splash"] = 0
            return None
        for hwnd in handles:
            _post_escape(hwnd)
        # Blender 5.x GHOST listens to Raw Input and ignores WM_KEYDOWN,
        # so we additionally inject a real Esc into the main window.
        _send_escape_input(_main_window())
        state["splash_tries"] += 1
        return SPLASH_WAIT
    except Exception as ex:  # noqa: BLE001
        print("CYCLESRX_VIEWPORT: splash: Win32 error: %s" % ex)
        state["splash"] = 0
        return None


def cycles_prefs():
    addons = bpy.context.preferences.addons
    for key in ("cycles", "Cycles"):
        if key in addons:
            return addons[key].preferences
    for mod in addons:
        if mod.module.endswith("cycles"):
            return mod.preferences
    return None


def find_view3ds():
    out = []
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                for space in area.spaces:
                    if space.type == "VIEW_3D":
                        out.append((win, area, space))
    return out


def find_view3d():
    spaces = find_view3ds()
    return spaces[0] if spaces else (None, None, None)


def force_rendered():
    """Switch all 3D viewports to Rendered (returns a list of states)."""
    states = []
    for win, area, space in find_view3ds():
        try:
            if space.shading.type != "RENDERED":
                space.shading.type = "RENDERED"
            states.append("%s/%s" % (win.screen.name, space.shading.type))
        except Exception as ex:
            states.append("err:%s" % ex)
    return states


def configure():
    prefs = cycles_prefs()
    if prefs is None:
        print("CYCLESRX_VIEWPORT: FAIL no cycles addon")
        return False
    try:
        prefs.compute_device_type = "HIP"
        prefs.get_devices()
    except Exception as ex:
        print("CYCLESRX_VIEWPORT: FAIL prefs HIP: %s" % ex)
        return False
    hip = [d for d in prefs.devices if d.type == "HIP"]
    if not hip:
        print("CYCLESRX_VIEWPORT: FAIL no HIP device")
        return False
    for d in prefs.devices:
        d.use = d.type == "HIP"

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True

    win, area, space = find_view3d()
    if space is None:
        print("CYCLESRX_VIEWPORT: FAIL could not find a 3D viewport")
        return False
    states = force_rendered()
    print("CYCLESRX_VIEWPORT: viewports -> %s" % states)
    if not any(s.endswith("/RENDERED") for s in states):
        print("CYCLESRX_VIEWPORT: FAIL failed to enable Rendered")
        return False
    try:
        space.overlay.show_overlays = False
    except Exception:
        pass
    print("CYCLESRX_VIEWPORT: viewport switched to Rendered, device=%s (%s), engine=%s"
          % (scene.cycles.device, hip[0].name, scene.render.engine))
    return True


def tick():
    if not state["configured"]:
        state["configured"] = True
        if not configure():
            bpy.ops.wm.quit_blender()
            return None
        return 0.5

    # Keep Rendered enabled: a file/workspace may redraw on top of it.
    force_rendered()
    try:
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
    except Exception:
        pass

    if time.time() - state["t0"] < WAIT:
        return 0.2

    if not state["shot"]:
        # Close the splash one attempt per tick: both PostMessageW and SendInput
        # are delivered only when Blender's main loop drains the queue.
        delay = close_splash()
        if delay is not None:
            return delay

        state["shot"] = True
        states = force_rendered()
        print("CYCLESRX_VIEWPORT: state before the screenshot: %s" % states)
        try:
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=3)
        except Exception as ex:
            print("CYCLESRX_VIEWPORT: redraw failed: %s" % ex)
        splash = state.get("splash", 0)
        if splash:
            print("CYCLESRX_VIEWPORT: WARNING: the splash is still there, screenshot saved as is")
        ok = False
        for op_name in ("screenshot", "screenshot_area"):
            op = getattr(bpy.ops.screen, op_name, None)
            if op is None:
                continue
            try:
                op(filepath=OUT)
                ok = True
                break
            except Exception as ex:
                print("CYCLESRX_VIEWPORT: %s failed: %s" % (op_name, ex))
        scene = bpy.context.scene
        samples = scene.cycles.samples
        if ok and os.path.isfile(OUT):
            print("CYCLESRX_VIEWPORT: OK shot=%s bytes=%d engine=%s device=%s samples=%d splash=%d"
                  % (OUT, os.path.getsize(OUT), scene.render.engine, scene.cycles.device,
                     samples, splash))
        else:
            print("CYCLESRX_VIEWPORT: FAIL screenshot was not captured")
        _remove_quietly(PROBE)
        bpy.ops.wm.quit_blender()
        return None
    return 0.5


bpy.app.timers.register(tick, first_interval=0.5)