import sys

import bpy
import numpy as np


def load(path):
    img = bpy.data.images.load(path)
    w, h = img.size
    return np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[::-1, :, :3]


a = load(sys.argv[-2])
b = load(sys.argv[-1])
d = np.abs(a - b).mean(-1)
h, w = d.shape
by, bx = 24, 60
print("ASCII карта |GPU-CPU| (каждый символ %dx%d px)" % (w // bx, h // by))
chars = " .:-=+*#%@"
for i in range(by):
    row = ""
    for j in range(bx):
        block = d[i * h // by:(i + 1) * h // by, j * w // bx:(j + 1) * w // bx]
        v = float(block.mean())
        k = min(9, int(v / 0.05 * 9))
        row += chars[k]
    print("%2d %s" % (i, row))
