import sys

import bpy
import numpy as np

path = sys.argv[-1]
img = bpy.data.images.load(path)
w, h = img.size
px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[::-1, :, :3]
print("IMAGE %dx%d  min %.4f max %.4f" % (w, h, float(px.min()), float(px.max())))
print("NaN %d  Inf %d" % (int(np.isnan(px).sum()), int(np.isinf(px).sum())))
row = px.mean(axis=(1, 2))
d = np.abs(np.diff(row))
print("row mean first %.4f last %.4f std %.5f" % (row[0], row[-1], row.std()))
print("max row jump %.5f at y=%d" % (d.max(), int(d.argmax())))
idx = np.argsort(d)[-5:][::-1]
print("top row jumps:", [(int(i), round(float(d[i]), 5)) for i in idx])
col = px.mean(axis=(0, 2))
dc = np.abs(np.diff(col))
print("max col jump %.5f at x=%d" % (dc.max(), int(dc.argmax())))
lum = px.mean(-1)
print("black %.3f%%  white %.3f%%" % (100 * (lum < 0.002).mean(), 100 * (lum > 0.995).mean()))
print("corners TL %.3f TR %.3f BL %.3f BR %.3f  center %.3f" % (
    lum[5, 5], lum[5, -5], lum[-5, 5], lum[-5, -5], lum[h // 2, w // 2]))
