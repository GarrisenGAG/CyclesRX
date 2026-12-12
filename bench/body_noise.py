"""Noise in a uniform dark window inside the silhouette (a window whose frame is dark too).

  body_noise.py a.png [b.png ...]
"""
import sys

import bpy
import numpy as np

N = 64
paths = sys.argv[sys.argv.index("--") + 1:]
for p in paths:
    img = bpy.data.images.load(p)
    w, h = img.size
    px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[:, :, :3]
    lum = 0.2126 * px[:, :, 0] + 0.7152 * px[:, :, 1] + 0.0722 * px[:, :, 2]
    best = None
    for cy in range(N, h - N, 16):
        for cx in range(N, w - N, 16):
            win = lum[cy - N:cy + N, cx - N:cx + N]
            if win.max() > 0.10:
                continue
            s = float(win.std())
            if best is None or s < best[0]:
                best = (s, cx, cy, float(win.mean()))
    if best is None:
        print("BODY %-30s no dark window" % p.split("/")[-1])
        continue
    s, cx, cy, m = best
    print("BODY %-30s center=(%d,%d) mean=%.5f std=%.5f" % (p.split("/")[-1].split("\\")[-1], cx, cy, m, s))
