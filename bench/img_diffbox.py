"""Where two images differ: bbox and the area that differs noticeably.

  img_diffbox.py a.png b.png [thr]
"""
import sys

import bpy
import numpy as np

a_p, b_p = sys.argv[-3], sys.argv[-2]
thr = float(sys.argv[-1]) if len(sys.argv[-1]) else 0.05
try:
    thr = float(sys.argv[-1])
except ValueError:
    thr = 0.05

def load(p):
    im = bpy.data.images.load(p)
    w, h = im.size
    return np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)[:, :, :3], w, h

A, w, h = load(a_p)
B, w2, h2 = load(b_p)
if (w, h) != (w2, h2):
    print("DIFFBOX size mismatch")
    raise SystemExit
d = np.abs(A - B).max(axis=2)
mask = d > thr
n = int(mask.sum())
print("DIFFBOX %dx%d pixels>%.2f: %d (%.3f%%) max=%.3f mean=%.5f"
      % (w, h, thr, n, 100.0 * n / (w * h), float(d.max()), float(d.mean())))
if n:
    ys, xs = np.nonzero(mask)
    print("DIFFBOX bbox x=%d..%d y(top)=%d..%d  (top-down coordinates)"
          % (xs.min(), xs.max(), h - 1 - ys.max(), h - 1 - ys.min()))
