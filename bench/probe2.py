"""Shape probe with a real HIP setup (otherwise Blender silently renders on CPU).

  probe2.py <plane|sphere|cube> <GPU|CPU> <out.png> <POINT|AREA|SUN>
"""
import sys

import bpy
from mathutils import Vector

shape = sys.argv[-4]
dev = sys.argv[-3]
out = sys.argv[-2]
ltype = sys.argv[-1]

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

import os
scene.cycles.samples = int(os.environ.get("PROBE_SAMPLES", "64"))
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = False
scene.render.resolution_x = 640
scene.render.resolution_y = 400
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = out
scene.view_settings.view_transform = "Standard"

_plane_size = float(os.environ.get("PROBE_SIZE", "10"))
if shape == "plane":
    bpy.ops.mesh.primitive_plane_add(size=_plane_size, location=(0, 0, 0))
elif shape == "sphere":
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, location=(0, 0, 0))
    if os.environ.get("PROBE_FLAT") != "1":
        bpy.ops.object.shade_smooth()
else:
    bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 0))
if os.environ.get("PROBE_SMOOTH") == "1" and shape != "sphere":
    bpy.ops.object.shade_smooth()

light_data = bpy.data.lights.new("L", type=ltype)
light_data.energy = 1000
if ltype == "AREA":
    light_data.size = 0.5
else:
    light_data.shadow_soft_size = 0.25
import os
light_data.use_shadow = os.environ.get("PROBE_NOSHADOW") != "1"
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

bpy.ops.render.render(write_still=True)
print("PROBE_DONE shape=%s dev=%s light=%s" % (shape, dev, ltype))
