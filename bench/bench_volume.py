"""Measure volumetric render time: cube with Principled Volume, GPU vs CPU.

  bench_volume.py <GPU|CPU> <out.png> <samples>
"""
import os
import sys
import time

import bpy
from mathutils import Vector

dev = sys.argv[-3]
out = sys.argv[-2]
samples = int(sys.argv[-1])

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

scene.cycles.samples = samples
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = False
scene.render.resolution_x = 320
scene.render.resolution_y = 200
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = out

bpy.ops.mesh.primitive_cube_add(size=2.0, location=(0, 0, 0))
cube = bpy.context.active_object
mat = bpy.data.materials.new("Vol")
mat.use_nodes = True
tree = mat.node_tree
nodes, links = tree.nodes, tree.links
for n in list(nodes):
    nodes.remove(n)
outn = nodes.new("ShaderNodeOutputMaterial")
vol = nodes.new("ShaderNodeVolumePrincipled")
vol.inputs["Density"].default_value = 4.0
vol.inputs["Color"].default_value = (0.6, 0.8, 1.0, 1.0)
links.new(vol.outputs["Volume"], outn.inputs["Volume"])
cube.data.materials.append(mat)

light_data = bpy.data.lights.new("L", type="POINT")
light_data.energy = 2000
light = bpy.data.objects.new("L", light_data)
light.location = (0, 0, 3.0)
scene.collection.objects.link(light)

cam_data = bpy.data.cameras.new("C")
cam = bpy.data.objects.new("C", cam_data)
cam.location = (0, -7.0, 1.5)
direction = Vector((0, 0, 0)) - cam.location
cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
scene.collection.objects.link(cam)
scene.camera = cam

t0 = time.perf_counter()
bpy.ops.render.render(write_still=True)
secs = time.perf_counter() - t0
print("VOL_BENCH dev=%s samples=%d secs=%.2f file=%s" % (dev, samples, secs, os.path.isfile(out)))
