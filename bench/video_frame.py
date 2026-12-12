"""Extract a video frame via the VSE (without the ffmpeg CLI).

  video_frame.py <in.mkv> <out.png> <frame>
"""
import sys

import bpy

inp, out, frame = sys.argv[-3], sys.argv[-2], int(sys.argv[-1])

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
se = scene.sequence_editor_create()
strips = se.strips if hasattr(se, "strips") else se.sequences
strip = strips.new_movie(name="v", filepath=inp, channel=1, frame_start=1)
try:
    el = strip.elements[0]
    w, h = el.orig_width, el.orig_height
except Exception:
    w, h = 640, 360
print("VIDEO size=%dx%d fps=%s frames=%s" % (w, h, scene.render.fps, strip.frame_final_duration))
scene.render.resolution_x = w
scene.render.resolution_y = h
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = out
scene.frame_set(frame)
bpy.ops.render.render(write_still=True)
print("VIDEO_FRAME saved=%s frame=%d" % (out, frame))
