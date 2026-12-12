"""Crop a PNG region and upscale it (nearest) to inspect the pixel structure.

  crop_zoom.py <in.png> <out.png> <x> <y> <w> <h> <scale>
Coordinates are in pixels from the top left corner.
"""
import sys

import bpy
import numpy as np

inp, out = sys.argv[-7], sys.argv[-6]
x, y, w, h, sc = (int(v) for v in sys.argv[-5:])

img = bpy.data.images.load(inp)
W, H = img.size
px = np.array(img.pixels[:], dtype=np.float32).reshape(H, W, 4)
# Blender: row 0 is the bottom one; convert y from top-down to bottom-up
y0 = H - y - h
crop = px[y0:y0 + h, x:x + w, :]
big = np.repeat(np.repeat(crop, sc, axis=0), sc, axis=1)
out_img = bpy.data.images.new("crop", width=big.shape[1], height=big.shape[0], alpha=True)
out_img.pixels = big.ravel().tolist()
out_img.filepath_raw = out
out_img.file_format = "PNG"
out_img.save()
print("CROP %dx%d -> %dx%d saved %s" % (w, h, big.shape[1], big.shape[0], out))
