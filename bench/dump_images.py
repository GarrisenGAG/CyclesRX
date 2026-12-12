"""Выгрузить все изображения из .blend в PNG для осмотра.

  dump_images.py <in.blend> <outdir>
"""
import os
import sys

import bpy

inp, outdir = sys.argv[-2], sys.argv[-1]
bpy.ops.wm.open_mainfile(filepath=inp)
os.makedirs(outdir, exist_ok=True)
for i, img in enumerate(bpy.data.images):
    name = "img_%02d_%s.png" % (i, "".join(c if c.isalnum() else "_" for c in img.name)[:40])
    path = os.path.join(outdir, name)
    print("IMG %r size=%s packed=%s filepath=%r" % (img.name, tuple(img.size),
                                                    bool(img.packed_file), img.filepath))
    try:
        if img.size[0] == 0:
            continue
        img.filepath_raw = path
        img.file_format = "PNG"
        img.save()
        print("  saved", path)
    except Exception as ex:
        print("  save failed:", ex)
