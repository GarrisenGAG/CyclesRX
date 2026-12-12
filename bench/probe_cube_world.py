"""Probe: cube with different face subdivision counts (testing the BVH/leaf hypothesis)."""
import sys

import bpy

cuts = int(sys.argv[-3])
dev = sys.argv[-2]
out = sys.argv[-1]

bpy.ops.wm.open_mainfile(filepath=bpy.data.filepath) if False else None
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = dev
scene.cycles.samples = 64
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = False
scene.render.resolution_x = 640
scene.render.resolution_y = 400
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = out
scene.view_settings.view_transform = "Standard"
world = bpy.data.worlds.new("W")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.051, 0.051, 0.051, 1.0)
scene.world = world

bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 0))
if cuts > 0:
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.subdivide(number_cuts=cuts)
    bpy.ops.object.mode_set(mode="OBJECT")

light_data = bpy.data.lights.new("L", type="POINT")
light_data.energy = 1000
light_data.shadow_soft_size = 0.25
light_data.use_shadow = True
light = bpy.data.objects.new("L", light_data)
light.location = (4.08, 1.0, 5.9)
scene.collection.objects.link(light)

cam_data = bpy.data.cameras.new("C")
cam = bpy.data.objects.new("C", cam_data)
cam.location = (7.36, -6.93, 4.96)
from mathutils import Vector

direction = Vector((0, 0, 0)) - cam.location
cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
scene.collection.objects.link(cam)
scene.camera = cam

bpy.ops.render.render(write_still=True)
print("PROBE_DONE cuts=%d %s" % (cuts, out))
