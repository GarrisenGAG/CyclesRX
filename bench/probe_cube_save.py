"""Build the same scene as probe_cube.py (cube, light, camera) and save the .blend."""
import bpy
from mathutils import Vector

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = "GPU"
scene.cycles.samples = 64
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = False
scene.render.resolution_x = 640
scene.render.resolution_y = 400
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.view_settings.view_transform = "Standard"

bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 0))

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
direction = Vector((0, 0, 0)) - cam.location
cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
scene.collection.objects.link(cam)
scene.camera = cam

bpy.ops.wm.save_as_mainfile(filepath=r"C:\Users\gxcea\Projects\Clang\CyclesRx\bench\probe_scene.blend")
print("SAVED")
