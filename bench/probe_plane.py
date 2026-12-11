"""Минимальная сцена-проба: плоскость + точечный свет + камера.

Нужна, чтобы отличить «теневой луч бьёт сам себя в t≈0» (плоскость тоже
почернеет) от «луч проходит сквозь объект» (плоскость останется светлой).
"""
import sys

import bpy
from mathutils import Vector

dev = sys.argv[-2]
out = sys.argv[-1]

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

bpy.ops.mesh.primitive_plane_add(size=10, location=(0, 0, 0))
plane = bpy.context.object

light_data = bpy.data.lights.new("L", type="POINT")
light_data.energy = 1000
light_data.use_shadow = True
light = bpy.data.objects.new("L", light_data)
light.location = (2, 2, 5)
scene.collection.objects.link(light)

cam_data = bpy.data.cameras.new("C")
cam = bpy.data.objects.new("C", cam_data)
cam.location = (0, -6, 3)
direction = Vector((0, 0, 0)) - cam.location
cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
scene.collection.objects.link(cam)
scene.camera = cam

bpy.ops.render.render(write_still=True)
print("PROBE_DONE", out)
