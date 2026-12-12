"""Render a single frame of a .blend to PNG (to compare with a frame from the video).

  render_one.py <in.blend> <out.png> <frame>
"""
import os
import sys
import time

import bpy

inp, out, frame = sys.argv[-3], sys.argv[-2], int(sys.argv[-1])

bpy.ops.wm.open_mainfile(filepath=inp)
scene = bpy.context.scene
if os.environ.get("CRX_DARKPARTS") == "1":
    mat = bpy.data.materials.new("PartsDark")
    mat.use_nodes = True
    bsdf = next((n for n in mat.node_tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled"), None)
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.03, 0.03, 0.03, 1.0)
        bsdf.inputs["Roughness"].default_value = 1.0
    for ob in bpy.data.objects:
        if ob.type == "MESH" and not ob.data.materials:
            ob.data.materials.append(mat)
            print("dark part", ob.name)
if os.environ.get("CRX_ASSIGN") == "1":
    mat = bpy.data.materials.get("Material.001") or (bpy.data.materials[0] if bpy.data.materials else None)
    for ob in bpy.data.objects:
        if ob.type == "MESH" and not ob.data.materials and mat:
            ob.data.materials.append(mat)
            print("assigned", mat.name, "->", ob.name)
if os.environ.get("CRX_NOUVWARP") == "1":
    for m in bpy.data.materials:
        if not m.use_nodes:
            continue
        for n in m.node_tree.nodes:
            if n.bl_idname == "ShaderNodeTexImage" and n.inputs["Vector"].is_linked:
                for l in list(n.inputs["Vector"].links):
                    m.node_tree.links.remove(l)
                print("uvwarp removed on", n.name)
if os.environ.get("CRX_NOCOMP") == "1":
    scene.render.use_compositing = False
    print("compositing disabled")
if os.environ.get("CRX_TEXSIZE"):
    _sz = int(os.environ["CRX_TEXSIZE"])
    for im in bpy.data.images:
        if im.size[0] > _sz:
            im.scale(_sz, _sz)
            print("tex scaled", im.name, _sz)
if os.environ.get("CRX_TEXINTERP"):
    _mode = os.environ["CRX_TEXINTERP"]
    for m in bpy.data.materials:
        if not m.use_nodes:
            continue
        for n in m.node_tree.nodes:
            if n.bl_idname == "ShaderNodeTexImage":
                try:
                    n.interpolation = _mode
                except Exception as ex:
                    print("interp fail", n.name, ex)
if os.environ.get("CRX_FLAT") == "1":
    for m in bpy.data.materials:
        if not m.use_nodes:
            continue
        bsdf = next((n for n in m.node_tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled"), None)
        if bsdf:
            for l in list(m.node_tree.links):
                if l.to_node == bsdf and l.to_socket.name == "Base Color":
                    m.node_tree.links.remove(l)
            bsdf.inputs["Base Color"].default_value = (0.02, 0.02, 0.02, 1.0)
if os.environ.get("CRX_DITHER") is not None:
    scene.render.dither_intensity = float(os.environ["CRX_DITHER"])
if os.environ.get("CRX_DENOISE") is not None:
    scene.cycles.use_denoising = os.environ["CRX_DENOISE"] == "1"
if os.environ.get("CRX_DN_GPU") is not None and hasattr(scene.cycles, "denoising_use_gpu"):
    scene.cycles.denoising_use_gpu = os.environ["CRX_DN_GPU"] == "1"
if os.environ.get("CRX_SAMPLES") is not None:
    scene.cycles.samples = int(os.environ["CRX_SAMPLES"])
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "HIP"
prefs.get_devices()
for d in prefs.devices:
    d.use = d.type == "HIP"
scene.cycles.device = "GPU"
scene.frame_start = frame
scene.frame_end = frame
scene.render.filepath = out
t0 = time.perf_counter()
bpy.ops.render.render(write_still=False)
img = bpy.data.images.get("Render Result")
if img is None:
    raise RuntimeError("no Render Result")
img.save_render(out)
print("ONE_FRAME dev=GPU frame=%d secs=%.1f samples=%s denoise=%s out=%s"
      % (frame, time.perf_counter() - t0, scene.cycles.samples,
         scene.cycles.use_denoising, out))
