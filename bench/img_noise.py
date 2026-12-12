"""Оценить высокочастотный шум изображения (Laplacian на тёмных участках).

  img_noise.py a.png [b.png ...]
"""
import sys

import bpy
import numpy as np

paths = sys.argv[sys.argv.index("--") + 1:]
for p in paths:
    img = bpy.data.images.load(p)
    w, h = img.size
    px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[:, :, :3]
    lum = 0.2126 * px[:, :, 0] + 0.7152 * px[:, :, 1] + 0.0722 * px[:, :, 2]
    # высокочастотная составляющая: лапласиан 3x3
    lap = (lum[:-2, 1:-1] + lum[2:, 1:-1] + lum[1:-1, :-2] + lum[1:-1, 2:]
           - 4.0 * lum[1:-1, 1:-1])
    dark = lum[1:-1, 1:-1] < 0.15
    bright = lum[1:-1, 1:-1] > 0.7
    def stat(mask):
        if mask.sum() == 0:
            return (0.0, 0.0, 0)
        v = np.abs(lap[mask])
        return (float(v.mean()), float(v.max()), int(mask.sum()))
    dm, dx, dn = stat(dark)
    bm, bx, bn = stat(bright)
    print("NOISE %-36s %dx%d darkHF=%.5f (n=%d) brightHF=%.5f (n=%d)"
          % (p.split("/")[-1].split("\\")[-1], w, h, dm, dn, bm, bn))
