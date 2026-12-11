import sys
import numpy as np
from PIL import Image

p = sys.argv[1]
im = np.asarray(Image.open(p).convert("RGB")).astype(np.float32) / 255.0
print("shape", im.shape, "min %.3f max %.3f" % (im.min(), im.max()))
print("NaN", int(np.isnan(im).sum()), "Inf", int(np.isinf(im).sum()))

row = im.mean(axis=(1, 2))
d = np.abs(np.diff(row))
print("row mean first %.4f last %.4f std %.4f" % (row[0], row[-1], row.std()))
print("max row jump %.4f at y=%d" % (d.max(), int(d.argmax())))
idx = np.argsort(d)[-5:][::-1]
print("top row jumps:", [(int(i), round(float(d[i]), 4)) for i in idx])

col = im.mean(axis=(0, 2))
dc = np.abs(np.diff(col))
print("max col jump %.4f at x=%d" % (dc.max(), int(dc.argmax())))

lum = im.mean(-1)
print("black(<0.002): %.3f%%  white(>0.995): %.3f%%" % (100 * (lum < 0.002).mean(), 100 * (lum > 0.995).mean()))
print("corners TL %.3f TR %.3f BL %.3f BR %.3f" % (lum[5, 5], lum[5, -5], lum[-5, 5], lum[-5, -5]))
print("center %.3f" % lum[lum.shape[0] // 2, lum.shape[1] // 2])
