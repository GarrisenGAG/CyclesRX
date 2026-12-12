"""Scene bisection: which objects are to blame. Modes:

  keepcam  keep the camera from the file, recreate light and cube
  keepall  keep the camera and light, recreate the cube
"""
import sys

import bpy
from mathutils import Vector

mode = sys.argv[-3]
dev = sys.argv[-2]
out = sys.argv[-1]

scene = bpy.context.scene
scene.cycles.device = dev
scene.cycles.samples = 64
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = False
scene.render.filepath = out

keep = {"CAMERA"}
if mode == "keepall":
    keep |= {"LIGHT"}

for obj in list(bpy.data.objects):
    if obj.type not in keep:
        bpy.data.objects.remove(obj, do_unlink=True)

if not any(o.type == "LIGHT" for o in bpy.data.objects):
    ld = bpy.data.lights.new("L2", type="POINT")
    ld.energy = 1000
    ld.shadow_soft_size = 0.25
    lo = bpy.data.objects.new("L2", ld)
    lo.location = (4.076, 1.005, 5.904)
    scene.collection.objects.link(lo)

if not any(o.type == "MESH" for o in bpy.data.objects):
    bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 0))

bpy.context.view_layer.update()

bpy.ops.render.render(write_still=True)
print("BISECT_DONE", mode, dev)
