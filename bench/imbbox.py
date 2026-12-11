import sys

import bpy
import numpy as np


def load(path):
    img = bpy.data.images.load(path)
    w, h = img.size
    return np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[::-1, :, :3], w, h


a, w, h = load(sys.argv[-2])
b, _, _ = load(sys.argv[-1])
lum = np.abs(a - b).mean(-1)
mask = lum > 0.10
ys, xs = np.nonzero(mask)
print("MASK %.2f%%  bbox x=%d..%d y=%d..%d" % (100 * mask.mean(), xs.min(), xs.max(), ys.min(), ys.max()))
# профиль по строкам: сколько пикселей маски в каждой строке (грубо, шаг 20)
for y in range(0, h, 40):
    row = mask[y]
    if row.any():
        x0, x1 = np.nonzero(row)[0][[0, -1]]
        print("y=%4d  x=%4d..%4d  n=%d" % (y, x0, x1, row.sum()))
