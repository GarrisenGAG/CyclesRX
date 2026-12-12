"""Quick PNG stats: mean brightness, black fraction, peak.

  blender -b --factory-startup --python bench/rx_pngstat.py -- a.png [b.png ...]
"""
import sys

import bpy
import numpy as np

for path in sys.argv[sys.argv.index("--") + 1:]:
    img = bpy.data.images.load(path)
    w, h = img.size
    px = np.array(img.pixels[:], dtype=np.float32).reshape(-1, 4)[:, :3]
    lum = 0.2126 * px[:, 0] + 0.7152 * px[:, 1] + 0.0722 * px[:, 2]
    black = float((lum < 1e-6).mean())
    # the pixels are already linear; convert to sRGB 8 bit for "as seen" values
    srgb = np.where(lum <= 0.0031308, 12.92 * lum, 1.055 * np.power(np.clip(lum, 0, None), 1 / 2.4) - 0.055)
    print("STAT %s %dx%d mean=%.5f black=%.4f max=%.4f  srgb_mean=%.1f srgb_black=%.4f"
          % (path.split("/")[-1].split("\\")[-1], w, h, float(lum.mean()), black,
             float(lum.max()), float(srgb.mean() * 255), float((srgb * 255 < 0.5).mean())))
