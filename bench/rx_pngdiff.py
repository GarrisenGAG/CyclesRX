"""Pixel difference of two PNGs (to check render determinism).

  blender -b --factory-startup --python bench/rx_pngdiff.py -- a.png b.png
"""
import sys

import bpy
import numpy as np

paths = sys.argv[sys.argv.index("--") + 1:]
a = bpy.data.images.load(paths[0])
b = bpy.data.images.load(paths[1])
pa = np.array(a.pixels[:], dtype=np.float32)
pb = np.array(b.pixels[:], dtype=np.float32)
if pa.size != pb.size:
    print("DIFF size mismatch %d vs %d" % (pa.size, pb.size))
    sys.exit(0)
d = np.abs(pa - pb)
mask = np.ones(d.size, dtype=bool)
mask[3::4] = False  # alpha is not of interest
d = d[mask]
print("DIFF max=%.6f mean=%.9f nonzero=%d of %d (%.2f%%)"
      % (float(d.max()), float(d.mean()), int((d > 0).sum()), d.size,
         100.0 * float((d > 0).sum()) / d.size))
