"""Проба с настоящей отбрасываемой тенью: плоскость + сфера-заслонка + точечный свет.

  probe3.py <GPU|CPU> <out.png> [blocker|noblocker]
"""
import sys

import bpy
from mathutils import Vector

dev = sys.argv[-3]
out = sys.argv[-2]
mode = sys.argv[-1] if len(sys.argv) >= 4 else "blocker"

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

scene.cycles.samples = 64
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = False
scene.render.resolution_x = 640
scene.render.resolution_y = 400
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = out
scene.view_settings.view_transform = "Standard"

bpy.ops.mesh.primitive_plane_add(size=10, location=(0, 0, 0))

if mode == "blocker":
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, location=(0, 0, 3.0))
    bpy.ops.object.shade_smooth()

light_data = bpy.data.lights.new("L", type="POINT")
light_data.energy = 2000
light_data.shadow_soft_size = 0.1
light_data.use_shadow = True
light = bpy.data.objects.new("L", light_data)
light.location = (3.0, 0.0, 7.0)
scene.collection.objects.link(light)

cam_data = bpy.data.cameras.new("C")
cam = bpy.data.objects.new("C", cam_data)
cam.location = (8.0, -8.0, 6.0)
direction = Vector((0, 0, 1.0)) - cam.location
cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
scene.collection.objects.link(cam)
scene.camera = cam

bpy.ops.render.render(write_still=True)
print("PROBE3_DONE dev=%s mode=%s" % (dev, mode))