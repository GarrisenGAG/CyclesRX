"""Probe OIDN GPU denoising (denoising_use_gpu flag) on gfx803.

  probe_dn.py <GPU|CPU> <out.png>
"""
import os
import sys
import time

import bpy
from mathutils import Vector

dev = sys.argv[-2]
out = sys.argv[-1]

bpy.ops.wm.read_factory_settings(use_empty=True)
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

scene.cycles.samples = 4
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = True
scene.cycles.denoiser = "OPENIMAGEDENOISE"
have_gpu_flag = hasattr(scene.cycles, "denoising_use_gpu")
if have_gpu_flag:
    scene.cycles.denoising_use_gpu = os.environ.get("PROBE_DN_GPU", "1") == "1"
print("DN_PROPS denoising_use_gpu=%s value=%s" % (have_gpu_flag,
      getattr(scene.cycles, "denoising_use_gpu", None)))

scene.render.resolution_x = 320
scene.render.resolution_y = 200
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = out
scene.view_settings.view_transform = "Standard"

bpy.ops.mesh.primitive_plane_add(size=10, location=(0, 0, 0))
light_data = bpy.data.lights.new("L", type="POINT")
light_data.energy = 1000
light_data.shadow_soft_size = 0.25
light = bpy.data.objects.new("L", light_data)
light.location = (4.08, 1.0, 5.9)
scene.collection.objects.link(light)

cam_data = bpy.data.cameras.new("C")
cam = bpy.data.objects.new("C", cam_data)
cam.location = (7.36, -6.93, 4.96)
direction = Vector((0, 0, 0)) - cam.location
cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
scene.collection.objects.link(cam)
scene.camera = cam

t0 = time.perf_counter()
bpy.ops.render.render(write_still=True)
print("DN_DONE dev=%s secs=%.2f out=%s" % (dev, time.perf_counter() - t0, os.path.isfile(out)))
