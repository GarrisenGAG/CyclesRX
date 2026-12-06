"""Принудительно перевести сцену на Cycles + GPU (HIP) перед рендером.

Запускается как `blender -b file.blend --python force_gpu.py`. Если HIP-устройства
нет, сцена останется на CPU — рендер всё равно выполнится.

Переменные: CYCLESRX_RENDER_SAMPLES — переопределить число сэмплов.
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
          % (scene.cycles.device, hip[0].name if hip else "нет HIP"))
else:
    scene.cycles.device = "CPU"
    print("CYCLESRX_RENDER: engine=CYCLES device=CPU (аддон cycles не найден)")
