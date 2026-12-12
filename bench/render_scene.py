"""Рендер готовой .blend-сцены на выбранном устройстве (для сверки GPU/CPU).

  render_scene.py <GPU|CPU> <out.png> <samples> <denoise 0|1> [resolution_x]

Открывает .blend через --factory-startup + wm.open_mainfile (передаётся
переменной CYCLESRX_SCENE), поэтому настройки сцены сохраняются, а устройство
задаётся явно — иначе Blender молча рендерит на CPU.
"""
import os
import sys
import time

import bpy

dev = sys.argv[-4]
out = sys.argv[-3]
samples = int(sys.argv[-2])
denoise = sys.argv[-1] == "1"

scene_path = os.environ["CYCLESRX_SCENE"]
res_x = int(os.environ.get("CYCLESRX_RES_X", "0"))

bpy.ops.wm.open_mainfile(filepath=scene_path)
scene = bpy.context.scene
scene.render.engine = "CYCLES"

prefs = bpy.context.preferences.addons["cycles"].preferences
if dev == "GPU":
    prefs.compute_device_type = "HIP"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type == "HIP"
    scene.cycles.device = "GPU"
else:
    prefs.compute_device_type = "NONE"
    scene.cycles.device = "CPU"

scene.cycles.samples = samples
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = denoise
if res_x:
    scene.render.resolution_x = res_x
    scene.render.resolution_y = max(1, int(round(res_x * 0.5625)))
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = out

t0 = time.perf_counter()
bpy.ops.render.render(write_still=True)
print("SCENE_BENCH dev=%s samples=%d denoise=%s res=%dx%d secs=%.2f out=%s"
      % (dev, samples, denoise, scene.render.resolution_x, scene.render.resolution_y,
         time.perf_counter() - t0, os.path.isfile(out)))
