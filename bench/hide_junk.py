"""Скрыть неиспользуемые неокрашенные части (остатки китбаша) и сохранить копию.

  hide_junk.py <in.blend> <out.blend>
"""
import sys

import bpy

inp, out = sys.argv[-2], sys.argv[-1]
bpy.ops.wm.open_mainfile(filepath=inp)
hidden = []
for ob in bpy.data.objects:
    if ob.type != "MESH":
        continue
    if ob.data.materials:
        continue
    if ob.hide_render:
        continue
    ob.hide_render = True
    ob.hide_viewport = True
    hidden.append(ob.name)
print("HIDDEN", hidden)
bpy.ops.wm.save_as_mainfile(filepath=out, copy=True)
print("SAVED", out)
