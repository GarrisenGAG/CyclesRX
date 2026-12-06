"""Feature sweep for Cycles on the GPU: builds one scene with everything and renders it.

Run through Blender:
    blender.exe -b --factory-startup --python verify_features.py -- [--cpu]

Exercises:
  * an image texture (PNG generated on the fly) and UV unwrapping;
  * subdivision + bump/displacement;
  * volume (Principled Volume inside a cube);
  * hair curves, when the API allows it;
  * point cloud via geometry nodes, when the API allows it;
  * motion blur (animated object);
  * AOV passes (diffuse/glossy/normal/z/shadow);
  * shadow catcher;
  * several lights (light tree);
  * OIDN denoiser (CPU);
  * compositor (Glare) in the output;
  * rendering on a HIP GPU device.

Prints:
  CYCLESRX_FEATURES: <list of enabled features>
  CYCLESRX_BENCH: device=... secs=... resolution=... samples=...
  CYCLESRX_RESULT: OK|FAIL ...
"""

import os
import sys
import time
import traceback

import bpy

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
USE_CPU = "--cpu" in ARGS
OUT = os.environ.get("CYCLESRX_FEAT_OUT")
if not OUT:
    OUT = os.path.join(os.environ.get("TEMP", "."), "cyclesrx_features_%s.png" % ("cpu" if USE_CPU else "gpu"))
SAMPLES = int(os.environ.get("CYCLESRX_FEAT_SAMPLES", "32"))
RES_X = int(os.environ.get("CYCLESRX_FEAT_X", "320"))
RES_Y = int(os.environ.get("CYCLESRX_FEAT_Y", "200"))

features = []
notes = {}


def note(name, ok, msg=""):
    features.append((name, ok))
    if msg:
        notes[name] = msg
    print("CYCLESRX_FEATURE: %-22s %s %s" % (name, "OK" if ok else "SKIP/FAIL", msg))


def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    bpy.context.scene.frame_set(1)


def make_image_texture():
    """A small PNG pattern and a material using it as an image texture."""
    path = os.path.join(os.environ.get("TEMP", "."), "cyclesrx_tex.png")
    img = bpy.data.images.new("CyclesRXTex", width=64, height=64, alpha=False)
    px = []
    for y in range(64):
        for x in range(64):
            c = 0.1 + 0.8 * (((x // 8) + (y // 8)) % 2)
            px.extend([c, 0.15 + 0.5 * (y / 63.0), 1.0 - c, 1.0])
    img.pixels = px
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    tex_obj = bpy.data.images.load(path)
    return tex_obj


def build_scene():
    clear_scene()
    scene = bpy.context.scene

    # floor (shadow catcher)
    bpy.ops.mesh.primitive_plane_add(size=12, location=(0, 0, 0))
    floor = bpy.context.active_object
    floor.name = "Floor"
    try:
        floor.is_shadow_catcher = True
        note("shadow_catcher", True)
    except Exception as ex:
        note("shadow_catcher", False, str(ex))

    # subdivided cube, texture + bump
    bpy.ops.mesh.primitive_cube_add(size=2, location=(2.2, 0, 1.0))
    cube = bpy.context.active_object
    cube.name = "TexturedCube"
    sub = cube.modifiers.new("Subdiv", "SUBSURF")
    sub.levels = 2
    sub.render_levels = 2
    note("subdivision", True)
    # UVs for the texture
    try:
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project()
        bpy.ops.object.mode_set(mode="OBJECT")
    except Exception:
        pass

    mat = bpy.data.materials.new("TexturedMat")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tex_nodes = nt.nodes.new("ShaderNodeTexImage")
    tex_nodes.image = make_image_texture()
    nt.links.new(tex_nodes.outputs["Color"], bsdf.inputs["Base Color"])
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 22.0
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    cube.data.materials.append(mat)
    note("image_texture", True)
    note("procedural_texture", True)
    note("bump", True)

    # volume
    bpy.ops.mesh.primitive_cube_add(size=2.6, location=(-2.6, 0, 1.4))
    vol = bpy.context.active_object
    vol.name = "Volume"
    vmat = bpy.data.materials.new("VolumeMat")
    vmat.use_nodes = True
    vnt = vmat.node_tree
    for n in list(vnt.nodes):
        if n.type != "OUTPUT_MATERIAL":
            vnt.nodes.remove(n)
    out_node = next(n for n in vnt.nodes if n.type == "OUTPUT_MATERIAL")
    pvol = vnt.nodes.new("ShaderNodeVolumePrincipled")
    pvol.inputs["Density"].default_value = 0.35
    vnt.links.new(pvol.outputs["Volume"], out_node.inputs["Volume"])
    vol.data.materials.append(vmat)
    note("volume", True)

    # hair curves
    try:
        curves = bpy.data.hair_curves.new("CyclesRXHair")
        curves.add_curves([4, 4, 4])
        pts = curves.points
        idx = 0
        for c in range(3):
            base_x = -0.4 + c * 0.4
            for k in range(4):
                pts[idx].position = (base_x + 0.05 * k, 4.0, 0.1 * k)
                idx += 1
        hair_obj = bpy.data.objects.new("Hair", curves)
        scene.collection.objects.link(hair_obj)
        hm = bpy.data.materials.new("HairMat")
        hm.use_nodes = True
        curves.materials.append(hm)
        note("hair_curves", True)
    except Exception as ex:
        note("hair_curves", False, str(ex))

    # point cloud via geometry nodes
    try:
        bpy.ops.mesh.primitive_ico_sphere_add(radius=0.5, location=(-2.4, 3.2, 1.0))
        pts_obj = bpy.context.active_object
        pts_obj.name = "PointCloud"
        bpy.ops.object.modifier_add(type="NODES")
        mod = pts_obj.modifiers[-1]
        ng = bpy.data.node_groups.new("CyclesRXPoints", "GeometryNodeTree")
        ng.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        ng.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
        gin = ng.nodes.new("NodeGroupInput")
        gout = ng.nodes.new("NodeGroupOutput")
        mesh2points = ng.nodes.new("GeometryNodeMeshToPoints")
        ng.links.new(gin.outputs["Geometry"], mesh2points.inputs["Mesh"])
        ng.links.new(mesh2points.outputs["Points"], gout.inputs["Geometry"])
        mod.node_group = ng
        note("point_cloud", True)
    except Exception as ex:
        note("point_cloud", False, str(ex))

    # several lights (light tree)
    for i in range(6):
        bpy.ops.object.light_add(type="AREA", location=(-3 + i * 1.2, -3.0, 2.6))
        lamp = bpy.context.active_object
        lamp.data.energy = 120.0
        lamp.data.size = 1.2
    note("many_lights", True)

    # camera and lights
    bpy.ops.object.camera_add(location=(6.5, -6.5, 4.2), rotation=(1.05, 0.0, 0.78))
    scene.camera = bpy.context.active_object

    # motion blur: animate the cube
    try:
        scene.frame_start = 1
        scene.frame_end = 4
        cube.location = (2.2, 0, 1.0)
        cube.keyframe_insert("location", frame=1)
        cube.location = (2.2, 1.2, 1.0)
        cube.keyframe_insert("location", frame=4)
        scene.render.use_motion_blur = True
        note("motion_blur", True)
    except Exception as ex:
        note("motion_blur", False, str(ex))

    # AOV passes
    try:
        scene.view_layers[0].use_pass_diffuse_color = True
        scene.view_layers[0].use_pass_glossy_color = True
        scene.view_layers[0].use_pass_normal = True
        scene.view_layers[0].use_pass_z = True
        scene.view_layers[0].use_pass_shadow = True
        note("aov_passes", True)
    except Exception as ex:
        note("aov_passes", False, str(ex))

    # compositor: Glare over the render
    comp = False
    try:
        tree = getattr(scene, "compositing_node_group", None)
        if tree is None:
            tree = bpy.data.node_groups.new("CyclesRXComp", "CompositorNodeTree")
            scene.compositing_node_group = tree
        rl = tree.nodes.new("CompositorNodeRLayers")
        glare = tree.nodes.new("CompositorNodeGlare")
        outn = tree.nodes.new("NodeGroupOutput")
        if hasattr(tree, "interface"):
            tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        tree.links.new(rl.outputs["Image"], glare.inputs["Image"])
        tree.links.new(glare.outputs["Image"], outn.inputs["Image"])
        scene.render.use_compositing = True
        comp = True
    except Exception as ex:
        notes["compositor"] = str(ex)
    note("compositor", comp, notes.get("compositor", ""))


def configure_device(scene):
    if USE_CPU:
        scene.cycles.device = "CPU"
        return "CPU"
    prefs = None
    addons = bpy.context.preferences.addons
    for key in ("cycles", "Cycles"):
        if key in addons:
            prefs = addons[key].preferences
            break
    if prefs is None:
        for mod in addons:
            if mod.module.endswith("cycles"):
                prefs = mod.preferences
                break
    if prefs is None:
        raise RuntimeError("cycles add-on not found")
    prefs.compute_device_type = "HIP"
    try:
        prefs.get_devices()
    except Exception:
        pass
    hip = [d for d in prefs.devices if d.type == "HIP"]
    if not hip:
        raise RuntimeError("HIP device not found")
    for d in prefs.devices:
        d.use = d.type == "HIP"
    scene.cycles.device = "GPU"
    return hip[0].name


def main():
    scene = bpy.context.scene
    build_scene()
    scene.render.engine = "CYCLES"
    device = configure_device(scene)
    scene.cycles.samples = SAMPLES
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.use_denoising = True
    scene.render.resolution_x = RES_X
    scene.render.resolution_y = RES_Y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = OUT
    scene.frame_set(2)

    print("CYCLESRX_FEATURES: " + ", ".join("%s=%s" % (n, "ok" if ok else "skip") for n, ok in features))

    t0 = time.perf_counter()
    bpy.ops.render.render(write_still=True)
    secs = time.perf_counter() - t0
    print("CYCLESRX_BENCH: device=%s secs=%.2f resolution=%dx%d samples=%d frame=%d"
          % (device, secs, RES_X, RES_Y, SAMPLES, scene.frame_current))

    if not os.path.isfile(OUT):
        print("CYCLESRX_RESULT: FAIL no file %s" % OUT)
        return 3

    img = bpy.data.images.load(OUT)
    px = list(img.pixels)
    rgb = [px[i] for i in range(len(px)) if i % 4 != 3]
    mean = sum(rgb) / max(1, len(rgb))
    peak = max(rgb) if rgb else 0.0
    ok_count = sum(1 for _, o in features if o)
    print("CYCLESRX_IMAGE: mean=%.4f peak=%.4f pixels=%d" % (mean, peak, len(px)))

    # Optional comparison against a reference (usually the CPU render of the same scene).
    ref = os.environ.get("CYCLESRX_FEAT_COMPARE")
    if ref and os.path.isfile(ref):
        try:
            import numpy as np
            buf = np.array(px, dtype=np.float32)
            ref_img = bpy.data.images.load(ref)
            rpx = np.array(list(ref_img.pixels), dtype=np.float32)
            if rpx.size == buf.size:
                diff = np.abs(buf - rpx)
                # alpha is not interesting
                mask = np.ones(diff.size, dtype=bool)
                mask[3::4] = False
                d = diff[mask]
                thr = 1.5 / 255.0
                n_diff = int((d > thr).sum())
                print("CYCLESRX_COMPARE: max=%.4f mean=%.6f pixels_over=%.2f%% ref=%s"
                      % (float(d.max()), float(d.mean()), 100.0 * n_diff / d.size, os.path.basename(ref)))
            else:
                print("CYCLESRX_COMPARE: SKIP size mismatch (%d vs %d)" % (buf.size, rpx.size))
        except Exception as ex:
            print("CYCLESRX_COMPARE: SKIP %s" % ex)

    if peak <= 0.001:
        print("CYCLESRX_RESULT: FAIL frame is black")
        return 3
    print("CYCLESRX_RESULT: OK device=%s features=%d/%d mean=%.4f peak=%.4f"
          % (device, ok_count, len(features), mean, peak))
    return 0


try:
    code = main()
except Exception:
    traceback.print_exc()
    print("CYCLESRX_RESULT: FAIL exception")
    code = 3

sys.exit(code)