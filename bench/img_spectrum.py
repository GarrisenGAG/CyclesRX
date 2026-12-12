"""Spectrum of an image patch: look for periodicity (dithering) vs white noise.

  img_spectrum.py <in.png> <x> <y> <size>
Coordinates are from the top left corner.
"""
import sys

import bpy
import numpy as np

p, x, y, n = sys.argv[-4], int(sys.argv[-3]), int(sys.argv[-2]), int(sys.argv[-1])
img = bpy.data.images.load(p)
w, h = img.size
px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[:, :, :3]
lum_full = 0.2126 * px[:, :, 0] + 0.7152 * px[:, :, 1] + 0.0722 * px[:, :, 2]

if x < 0:
    best = None
    for cy in range(n, h - n, 40):
        for cx in range(n, w - n, 40):
            win = lum_full[cy - 32:cy + 32, cx - 32:cx + 32]
            if win.mean() > 0.08:
                continue
            s = float(win.std())
            if best is None or s < best[0]:
                best = (s, cx, cy)
    if best is None:
        print("SPEC no dark window")
        raise SystemExit
    _, x, y = best
    print("SPEC auto center x=%d y=%d (top-left)" % (x, y))

y0 = h - y - n
patch = px[y0:y0 + n, x:x + n]
lum = 0.2126 * patch[:, :, 0] + 0.7152 * patch[:, :, 1] + 0.0722 * patch[:, :, 2]
lum = lum - lum.mean()
spec = np.abs(np.fft.fftshift(np.fft.fft2(lum)))
cy = n // 2
spec[cy, cy] = 0.0  # DC
flat = spec.ravel()
idx = np.argsort(flat)[::-1][:6]
print("SPEC patch mean=%.5f std=%.5f" % (float(lum.mean()), float(lum.std())))
for i in idx:
    fy, fx = divmod(int(i), n)
    print("  peak fy=%d fx=%d (period %.1f px) amp=%.1f" % (fy - cy, fx - cy,
          n / max(1, abs(fy - cy) + abs(fx - cy)) if (fy != cy or fx != cy) else 0,
          float(flat[i])))
# coarse 24x24 ASCII map
k = max(1, n // 24)
for ry in range(0, n, k):
    row = ""
    for rx in range(0, n, k):
        v = lum[ry:ry + k, rx:rx + k].mean()
        row += " " if v < -0.004 else ("." if v < 0.004 else ("+" if v < 0.02 else "#"))
    print("  |" + row + "|")
