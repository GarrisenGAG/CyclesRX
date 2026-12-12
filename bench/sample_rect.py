"""Печать RGB-значений в прямоугольнике (диагностика дыры/патча).

  sample_rect.py <in.png> <x> <y> <w> <h> [step]
"""
import sys

import bpy
import numpy as np

p, x, y, w, h = sys.argv[-6], *(int(v) for v in sys.argv[-5:-1])
step = int(sys.argv[-1])
img = bpy.data.images.load(p)
W, H = img.size
px = np.array(img.pixels[:], dtype=np.float32).reshape(H, W, 4)[:, :, :3]
for yy in range(y, y + h, step):
    row = []
    for xx in range(x, x + w, step):
        r, g, b = px[H - 1 - yy, xx]
        row.append("%.2f" % (0.2126 * r + 0.7152 * g + 0.0722 * b))
    print("ROW y=%4d  %s" % (yy, " ".join(row)))
