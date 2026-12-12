"""Disable dithering in the compositor (Intensity=0 on the 'Dithering' groups).

  fix_dither.py <in.blend> <out.blend>
"""
import sys

import bpy

inp, out = sys.argv[-2], sys.argv[-1]
bpy.ops.wm.open_mainfile(filepath=inp)
scene = bpy.context.scene
g = getattr(scene, "compositing_node_group", None)
n_fixed = 0
if g:
    for n in g.nodes:
        if n.bl_idname == "CompositorNodeGroup" and n.node_tree and n.node_tree.name.startswith("Dithering"):
            for sock_name in ("Intensity",):
                sock = n.inputs.get(sock_name)
                if sock is not None:
                    print("FIX %s.%s: %.3f -> 0" % (n.name, sock_name, sock.default_value))
                    sock.default_value = 0.0
                    n_fixed += 1
bpy.ops.wm.save_as_mainfile(filepath=out, copy=True)
print("FIXED nodes=%d saved=%s" % (n_fixed, out))
