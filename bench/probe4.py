"""How the shadow bug depends on the distance to the light.

  probe4.py <GPU|CPU> <out.png> <light_z>
"""
import os
import sys

import bpy
from mathutils import Vector

dev = sys.argv[-3]
out = sys.argv[-2]
light_z = float(sys.argv[-1])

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
if os.environ.get("PROBE_TMB"):
    scene.cycles.transparent_max_bounces = int(os.environ["PROBE_TMB"])
scene.render.resolution_x = 320
scene.render.resolution_y = 200
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_depth = "16"
scene.render.filepath = out
scene.view_settings.view_transform = "Standard"

bpy.ops.mesh.primitive_plane_add(size=10, location=(0, 0, 0))

light_data = bpy.data.lights.new("L", type="POINT")
light_data.energy = 1000
light_data.shadow_soft_size = 0.0
light_data.use_shadow = True
light = bpy.data.objects.new("L", light_data)
light.location = (0.0, 0.0, light_z)
scene.collection.objects.link(light)

cam_data = bpy.data.cameras.new("C")
cam = bpy.data.objects.new("C", cam_data)
cam.location = (0.0, -6.0, 4.0)
direction = Vector((0, 0, 0)) - cam.location
cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
scene.collection.objects.link(cam)
scene.camera = cam

bpy.ops.render.render(write_still=True)
print("PROBE4_DONE dev=%s z=%s" % (dev, light_z))
