"""Find faces whose UV area lands on bright parts of the texture.

  face_uv_report.py <in.blend>
"""
import sys

import bpy
import numpy as np

inp = sys.argv[-1]
bpy.ops.wm.open_mainfile(filepath=inp)

img = None
for im in bpy.data.images:
    if im.size[0] >= 1000 and im.name.lower().startswith("\u0431\u0435\u0437"):  # Cyrillic prefix meaning "without"
        img = im
        break
if img is None:
    img = max((im for im in bpy.data.images if im.size[0] > 0), key=lambda im: im.size[0] * im.size[1])
w, h = img.size
tex = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[:, :, :3]
lum = 0.2126 * tex[:, :, 0] + 0.7152 * tex[:, :, 1] + 0.0722 * tex[:, :, 2]
print("TEX %r %dx%d mean=%.3f" % (img.name, w, h, float(lum.mean())))

for ob in bpy.data.objects:
    if ob.type != "MESH":
        continue
    me = ob.data
    if not me.uv_layers:
        print("OBJ", ob.name, "no uv")
        continue
    uv = me.uv_layers.active.data
    print("OBJ %r polys=%d verts=%d" % (ob.name, len(me.polygons), len(me.vertices)))
    rows = []
    for p in me.polygons:
        us, vs = [], []
        for li in p.loop_indices:
            u, v = uv[li].uv
            us.append(u % 1.0)
            vs.append(v % 1.0)
        u, v = sum(us) / len(us), sum(vs) / len(vs)
        px = min(w - 1, max(0, int(u * w)))
        py = min(h - 1, max(0, int(v * h)))
        L = float(lum[py, px])
        c = me.vertices[p.vertices[0]].co
        rows.append((L, p.index, u, v, len(p.vertices), tuple(round(x, 3) for x in c)))
    rows.sort(reverse=True)
    print("  uv luminance per face (top 8):")
    for L, idx, u, v, nv, co in rows[:8]:
        print("   L=%.3f poly=%3d uv=(%.3f,%.3f) nv=%d v0=%s" % (L, idx, u, v, nv, co))
