"""Check the interactive Cycles viewport on the GPU (runs in GUI mode).

    blender.exe --factory-startup --python viewport_check.py

The script enables the HIP device, switches the 3D viewport to Rendered (that
is the Cycles viewport render), waits a few seconds, grabs a screenshot of the
window and closes Blender. Prints `CYCLESRX_VIEWPORT: OK ...` / `FAIL ...`.

Environment: CYCLESRX_VIEWPORT_SHOT is the screenshot path, CYCLESRX_VIEWPORT_WAIT
is how many seconds to wait for the render (default 8).
"""

import os
import time

import bpy

OUT = os.environ.get("CYCLESRX_VIEWPORT_SHOT") or os.path.join(
    os.environ.get("TEMP", "."), "cyclesrx_viewport.png")
WAIT = float(os.environ.get("CYCLESRX_VIEWPORT_WAIT", "8"))

state = {"t0": time.time(), "shot": False, "configured": False}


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
        print("CYCLESRX_VIEWPORT: FAIL cycles add-on not found")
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
        print("CYCLESRX_VIEWPORT: FAIL no 3D viewport found")
        return False
    states = force_rendered()
    print("CYCLESRX_VIEWPORT: viewports -> %s" % states)
    if not any(s.endswith("/RENDERED") for s in states):
        print("CYCLESRX_VIEWPORT: FAIL could not enable Rendered")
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

    # Keep Rendered enabled: files/workspaces may redraw over it.
    force_rendered()
    try:
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
    except Exception:
        pass

    if time.time() - state["t0"] < WAIT:
        return 0.2

    if not state["shot"]:
        state["shot"] = True
        states = force_rendered()
        print("CYCLESRX_VIEWPORT: state before screenshot: %s" % states)
        try:
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=3)
        except Exception as ex:
            print("CYCLESRX_VIEWPORT: redraw failed: %s" % ex)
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
            print("CYCLESRX_VIEWPORT: OK shot=%s bytes=%d engine=%s device=%s samples=%d"
                  % (OUT, os.path.getsize(OUT), scene.render.engine, scene.cycles.device, samples))
        else:
            print("CYCLESRX_VIEWPORT: FAIL screenshot not captured")
        bpy.ops.wm.quit_blender()
        return None
    return 0.5


bpy.app.timers.register(tick, first_interval=0.5)