"""Force the scene onto Cycles + GPU (HIP) before rendering.

Run as `blender -b file.blend --python force_gpu.py`. If there is no HIP device,
the scene stays on CPU — the render still happens.

Variables: CYCLESRX_RENDER_SAMPLES — override the number of samples.
"""

import os

import bpy


def cycles_prefs():
    addons = bpy.context.preferences.addons
    for key in ("cycles", "Cycles"):
        if key in addons:
            return addons[key].preferences
    for mod in addons:
        if mod.module.endswith("cycles"):
            return mod.preferences
    return None


scene = bpy.context.scene
scene.render.engine = "CYCLES"

samples = os.environ.get("CYCLESRX_RENDER_SAMPLES")
if samples:
    scene.cycles.samples = int(samples)

prefs = cycles_prefs()
if prefs is not None:
    try:
        prefs.compute_device_type = "HIP"
        prefs.get_devices()
    except Exception:
        pass
    hip = [d for d in prefs.devices if d.type == "HIP"]
    for d in prefs.devices:
        d.use = d.type == "HIP"
    scene.cycles.device = "GPU" if hip else "CPU"
    print("CYCLESRX_RENDER: engine=CYCLES device=%s (%s)"
          % (scene.cycles.device, hip[0].name if hip else "no HIP"))
else:
    scene.cycles.device = "CPU"
    print("CYCLESRX_RENDER: engine=CYCLES device=CPU (cycles add-on not found)")
