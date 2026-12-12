"""Проба: плоскость без shadow-visibility — проверка, что ложное попадание
приходит именно от самой плоскости.

  probe6.py <GPU|CPU> <out.png> <size> [light_z]
"""
import os
import sys

import bpy
from mathutils import Vector

dev = sys.argv[-4]
out = sys.argv[-3]
size = float(sys.argv[-2])
lz = float(sys.argv[-1])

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

scene.cycles.samples = 1
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = False
scene.render.resolution_x = 320
scene.render.resolution_y = 200
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = out
scene.view_settings.view_transform = "Standard"

bpy.ops.mesh.primitive_plane_add(size=size, location=(0, 0, 0))
plane = bpy.context.active_object
plane.visible_shadow = os.environ.get("PROBE_NOSHADOWVIS") != "1"

light_data = bpy.data.lights.new("L", type="POINT")
light_data.energy = 1000
light_data.shadow_soft_size = 0.0
light = bpy.data.objects.new("L", light_data)
light.location = (0.0, 0.0, lz)
scene.collection.objects.link(light)

cam_data = bpy.data.cameras.new("C")
cam = bpy.data.objects.new("C", cam_data)
cam.location = (0.0, -6.0, 4.0)
direction = Vector((0, 0, 0)) - cam.location
cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
scene.collection.objects.link(cam)
scene.camera = cam

bpy.ops.render.render(write_still=True)
print("PROBE6_DONE dev=%s size=%s lz=%s shadowvis=%s" % (dev, size, lz, plane.visible_shadow))
