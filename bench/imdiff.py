import sys

import bpy
import numpy as np


def load(path):
    img = bpy.data.images.load(path)
    w, h = img.size
    px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[::-1, :, :3]
    return px


a = load(sys.argv[-3])
b = load(sys.argv[-2])
out = sys.argv[-1]
print("PAIR shapes", a.shape, b.shape)
d = np.abs(a - b)
lum = d.mean(-1)
print("MAX %.4f  MEAN %.5f  P99 %.4f  P999 %.4f" % (d.max(), d.mean(), np.percentile(lum, 99), np.percentile(lum, 99.9)))
# where the largest differences are
flat = lum.ravel()
idx = np.argsort(flat)[-5:][::-1]
h, w = lum.shape
print("worst pixels:", [(int(i // w), int(i % w), round(float(flat[i]), 4)) for i in idx])
# fraction of pixels whose difference exceeds the thresholds
for t in (0.02, 0.05, 0.1, 0.2):
    print("diff>%.2f: %.4f%%" % (t, 100 * (lum > t).mean()))
# difference map (boosted), in sRGB view
heat = np.clip(lum * 8.0, 0, 1)
rgba = np.ones((h, w, 4), dtype=np.float32)
rgba[..., 0] = heat
rgba[..., 1] = heat * 0.3
rgba[..., 2] = 1 - heat
rgba[..., 3] = 1
img = bpy.data.images.new("diff", width=w, height=h, alpha=True)
img.pixels = rgba[::-1].ravel().tolist()
img.filepath_raw = out
img.file_format = "PNG"
img.save()
print("SAVED", out)
