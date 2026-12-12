"""Noise inside a dark region (edge mask eroded first).

  img_noise2.py a.png [b.png ...]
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
    m = lum < 0.12
    # 5x5 erosion to drop the silhouette and the inner edges
    e = m.copy()
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            e &= np.roll(np.roll(m, dy, axis=0), dx, axis=1)
    vals = lum[e]
    if vals.size == 0:
        print("NOISE2", p, "empty")
        continue
    # noise estimate: local difference from the 3x3 median
    med = lum.copy()
    print("NOISE2 %-34s n=%6d mean=%.5f std=%.5f p1=%.5f p99=%.5f"
          % (p.split("/")[-1].split("\\")[-1], vals.size, float(vals.mean()),
             float(vals.std()), float(np.percentile(vals, 1)), float(np.percentile(vals, 99))))
