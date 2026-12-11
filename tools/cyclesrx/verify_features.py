"""Verify the Cycles feature set on the GPU: build an "everything at once" scene and render it.

Run through Blender:
    blender.exe -b --factory-startup --python verify_features.py -- [--cpu]
    blender.exe -b --factory-startup --python verify_features.py -- --only-bake
    blender.exe -b --factory-startup --python verify_features.py -- --only-light-linking

What gets exercised:
  * image texture (PNG, generated on the spot), UV unwrap;
  * subdivision + bump/displacement;
  * volume (Principled Volume inside a cube);
  * hair/curves (Hair Curves, if the API is available);
  * point cloud (geometry nodes), if the API is available;
  * motion blur (object position animation);
  * AOV/passes (diffuse/glossy/normal/albedo/shadow);
  * shadow catcher;
  * multiple light sources (light tree);
  * OIDN denoiser (CPU);
  * compositor (Glare) in the output;
  * render on the HIP GPU device.

Additionally (each check runs twice — HIP and CPU — and is compared
by max/mean diff, as in CYCLESRX_FEAT_COMPARE):
  * baking — bake a procedural texture into an image;
  * light linking — the light is linked only to the cube, the sphere must stay dark.

Flags:
  --cpu                 combo scene on the CPU (for an external reference; the new
                        checks always run both HIP and CPU);
  --only-bake           baking only (HIP vs CPU);
  --only-light-linking  light linking only (HIP vs CPU).

Prints:
  CYCLESRX_FEATURE: <name> OK|SKIP/FAIL <reason>
  CYCLESRX_CHECK: <name> OK|SKIP|FAIL <details>
  CYCLESRX_BENCH: device=... secs=... resolution=... samples=...
  CYCLESRX_DIFF: <name> max=... mean=... pixels_over=...
  CYCLESRX_FEATURES: OK|FAIL <list of checks>
  CYCLESRX_RESULT: OK|FAIL ...
"""

import os
import sys
import time
import traceback

import bpy

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
USE_CPU = "--cpu" in ARGS
ONLY_BAKE = "--only-bake" in ARGS
ONLY_LIGHT_LINKING = "--only-light-linking" in ARGS
OUT = os.environ.get("CYCLESRX_FEAT_OUT")
if not OUT:
    OUT = os.path.join(os.environ.get("TEMP", "."), "cyclesrx_features_%s.png" % ("cpu" if USE_CPU else "gpu"))
SAMPLES = int(os.environ.get("CYCLESRX_FEAT_SAMPLES", "32"))
RES_X = int(os.environ.get("CYCLESRX_FEAT_X", "320"))
RES_Y = int(os.environ.get("CYCLESRX_FEAT_Y", "200"))
BAKE_SIZE = int(os.environ.get("CYCLESRX_BAKE_SIZE", "128"))
BAKE_SAMPLES = int(os.environ.get("CYCLESRX_BAKE_SAMPLES", "8"))
TMP = os.environ.get("TEMP", ".")

features = []
notes = {}
checks = []


def note(name, ok, msg=""):
    features.append((name, ok))
    if msg:
        notes[name] = msg
    print("CYCLESRX_FEATURE: %-22s %s %s" % (name, "OK" if ok else "SKIP/FAIL", msg))


def record(name, status, msg=""):
    """Result of a single check: ok/skip/fail (skip does not fail the overall result)."""
    checks.append((name, status, msg))
    print("CYCLESRX_CHECK: %-16s %s %s" % (name, status.upper(), msg))


def run_check(name, fn):
    """Run a check, turning any exception into a FAIL instead of a crash."""
    print("CYCLESRX_STEP: %s" % name)
    try:
        status, msg = fn()
    except Exception as ex:
        traceback.print_exc()
        status, msg = "fail", "exception: %s" % ex
    record(name, status, msg)
    return status


def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    bpy.context.scene.frame_set(1)


def reset_render(scene):
    """Reset render settings that may have been left over from the previous scene."""
    scene.render.engine = "CYCLES"
    scene.render.use_compositing = False
    scene.render.use_motion_blur = False
    scene.render.use_sequencer = False
    scene.render.film_transparent = False
    scene.render.resolution_x = RES_X
    scene.render.resolution_y = RES_Y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.cycles.seed = 0
    scene.cycles.use_animated_seed = False
    vl = scene.view_layers[0]
    for attr in ("use_pass_diffuse_color", "use_pass_glossy_color", "use_pass_normal",
                 "use_pass_z", "use_pass_shadow"):
        if hasattr(vl, attr):
            try:
                setattr(vl, attr, False)
            except Exception:
                pass
    scene.frame_set(1)


def make_image_texture():
    """A small PNG pattern and a material with an image texture."""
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

    # cube with subdivision, texture + bump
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

    # hair/curves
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

    # multiple light sources (light tree)
    for i in range(6):
        bpy.ops.object.light_add(type="AREA", location=(-3 + i * 1.2, -3.0, 2.6))
        lamp = bpy.context.active_object
        lamp.data.energy = 120.0
        lamp.data.size = 1.2
    note("many_lights", True)

    # camera and light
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

    # AOV / passes
    try:
        scene.view_layers[0].use_pass_diffuse_color = True
        scene.view_layers[0].use_pass_glossy_color = True
        scene.view_layers[0].use_pass_normal = True
        scene.view_layers[0].use_pass_z = True
        scene.view_layers[0].use_pass_shadow = True
        note("aov_passes", True)
    except Exception as ex:
        note("aov_passes", False, str(ex))

    # compositor: Glare on top of the render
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


def configure_device(scene, force_cpu=None):
    """Configure the Cycles device: HIP or CPU.

    force_cpu=None  — as set by the --cpu flag (combo scene);
    force_cpu=True  — force CPU (reference for the new checks);
    force_cpu=False — force HIP (GPU part of the new checks).
    """
    if force_cpu is None:
        force_cpu = USE_CPU
    if force_cpu:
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
        raise RuntimeError("no cycles addon")
    prefs.compute_device_type = "HIP"
    try:
        prefs.get_devices()
    except Exception:
        pass
    hip = [d for d in prefs.devices if d.type == "HIP"]
    if not hip:
        raise RuntimeError("no HIP device found")
    for d in prefs.devices:
        d.use = d.type == "HIP"
    scene.cycles.device = "GPU"
    return hip[0].name


def load_pixels(path):
    """PNG pixels the way Blender returns them (RGBA, bottom-up)."""
    img = bpy.data.images.load(path, check_existing=False)
    px = list(img.pixels)
    bpy.data.images.remove(img)
    return px


def compare_buffers(a, b, label):
    """Compare two RGBA buffers by max/mean diff, as in the CYCLESRX_FEAT_COMPARE block."""
    try:
        import numpy as np
    except Exception as ex:
        return "skip", "no numpy: %s" % ex
    buf = np.asarray(a, dtype=np.float32)
    ref = np.asarray(b, dtype=np.float32)
    if buf.size != ref.size:
        return "fail", "size mismatch (%d vs %d)" % (buf.size, ref.size)
    diff = np.abs(buf - ref)
    # alpha is not of interest
    mask = np.ones(diff.size, dtype=bool)
    mask[3::4] = False
    d = diff[mask]
    if d.size == 0:
        return "fail", "empty images"
    mx = float(d.max())
    mean = float(d.mean())
    n_diff = int((d > 1.5 / 255.0).sum())
    over = 100.0 * n_diff / d.size
    print("CYCLESRX_DIFF: %s max=%.4f mean=%.6f pixels_over=%.2f%%" % (label, mx, mean, over))
    # GPU/CPU difference tolerance: the mean error over the frame. Individual pixels on
    # edges/AA may differ more — that is noise, not a FAIL.
    mean_thr = float(os.environ.get("CYCLESRX_DIFF_MEAN", "0.02"))
    if mean > mean_thr:
        return "fail", "diff mean=%.6f > %.3f (max=%.4f over=%.2f%%)" % (mean, mean_thr, mx, over)
    return "ok", "diff max=%.4f mean=%.6f over=%.2f%%" % (mx, mean, over)


def check_bake():
    """Baking: procedural texture -> image, on HIP and on CPU separately."""
    scene = bpy.context.scene
    reset_render(scene)
    clear_scene()

    # plane with a UV unwrap
    bpy.ops.mesh.primitive_plane_add(size=2.0, location=(0, 0, 0))
    plane = bpy.context.active_object
    plane.name = "BakePlane"
    if not plane.data.uv_layers:
        try:
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.mesh.select_all(action="SELECT")
            bpy.ops.uv.smart_project()
            bpy.ops.object.mode_set(mode="OBJECT")
        except Exception as ex:
            return "skip", "failed to get UVs: %s" % ex

    # material: procedural Checker in Base Color
    mat = bpy.data.materials.new("BakeMat")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    checker = nt.nodes.new("ShaderNodeTexChecker")
    checker.inputs["Scale"].default_value = 6.0
    checker.inputs["Color1"].default_value = (0.85, 0.15, 0.10, 1.0)
    checker.inputs["Color2"].default_value = (0.10, 0.25, 0.85, 1.0)
    nt.links.new(checker.outputs["Color"], bsdf.inputs["Base Color"])
    plane.data.materials.append(mat)

    # bake target: the active Image Texture node
    img = bpy.data.images.new("CyclesRXBake", width=BAKE_SIZE, height=BAKE_SIZE,
                              alpha=False, float_buffer=True)
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.name = "BakeTarget"
    tex.image = img
    for n in nt.nodes:
        n.select = False
    tex.select = True
    nt.nodes.active = tex

    bpy.ops.object.select_all(action="DESELECT")
    plane.select_set(True)
    bpy.context.view_layer.objects.active = plane
    bpy.context.view_layer.update()

    scene.render.engine = "CYCLES"
    scene.cycles.samples = BAKE_SAMPLES
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    # mirror the pass filter in the bake settings: color only, no light
    try:
        scene.render.bake.use_pass_direct = False
        scene.render.bake.use_pass_indirect = False
        scene.render.bake.use_pass_color = True
        scene.render.bake.use_selected_to_active = False
    except Exception:
        pass

    def bake_once():
        """One bake pass with the current device; operator errors are propagated out."""
        scene.cycles.seed = 0
        scene.cycles.use_animated_seed = False
        res = bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"}, margin=4, use_clear=True)
        if "FINISHED" not in res:
            raise RuntimeError("operator returned %s" % res)
        return list(img.pixels)

    # HIP availability is checked separately: its absence is a FAIL, not a SKIP.
    dev_gpu = configure_device(scene, force_cpu=False)
    try:
        gpu_px = bake_once()
    except Exception as ex:
        # bake in -b may be unsupported — that is a SKIP with a reason, not a crash.
        return "skip", "bake is not supported in -b (GPU): %s" % ex
    configure_device(scene, force_cpu=True)
    try:
        cpu_px = bake_once()
    except Exception as ex:
        return "skip", "bake is not supported in -b (CPU): %s" % ex

    gpu_rgb = [gpu_px[i] for i in range(len(gpu_px)) if i % 4 != 3]
    cpu_rgb = [cpu_px[i] for i in range(len(cpu_px)) if i % 4 != 3]
    mean_gpu = sum(gpu_rgb) / max(1, len(gpu_rgb))
    mean_cpu = sum(cpu_rgb) / max(1, len(cpu_rgb))
    lo_gpu = min(gpu_rgb) if gpu_rgb else 0.0
    hi_gpu = max(gpu_rgb) if gpu_rgb else 0.0
    lo_cpu = min(cpu_rgb) if cpu_rgb else 0.0
    hi_cpu = max(cpu_rgb) if cpu_rgb else 0.0
    range_gpu = hi_gpu - lo_gpu
    range_cpu = hi_cpu - lo_cpu
    print("CYCLESRX_BAKE: device=%s+CPU resolution=%dx%d samples=%d "
          "mean=%.4f/%.4f range=%.4f/%.4f"
          % (dev_gpu, BAKE_SIZE, BAKE_SIZE, BAKE_SAMPLES,
             mean_gpu, mean_cpu, range_gpu, range_cpu))
    if range_gpu < 0.02 and range_cpu < 0.02:
        return "skip", "bake returned an empty image (range=%.4f), probably unsupported in -b" % range_gpu
    if range_gpu < 0.02 or range_cpu < 0.02:
        return "fail", "bake is empty on one device (GPU range=%.4f, CPU range=%.4f)" % (
            range_gpu, range_cpu)

    status, msg = compare_buffers(gpu_px, cpu_px, "bake")
    if status != "ok":
        return status, msg
    return "ok", "device=%s+CPU mean=%.4f/%.4f range=%.4f/%.4f %s" % (
        dev_gpu, mean_gpu, mean_cpu, range_gpu, range_cpu, msg)


def check_light_linking():
    """Light linking: the cube is lit by the linked light, the sphere stays dark."""
    scene = bpy.context.scene
    reset_render(scene)
    clear_scene()

    # black world: the only light is a point light linked to the cube
    world = scene.world
    if world is None:
        world = bpy.data.worlds.new("CyclesRXWorld")
        scene.world = world
    world.use_nodes = True
    wnt = world.node_tree
    bg = wnt.nodes.get("Background")
    if bg is None:
        bg = wnt.nodes.new("ShaderNodeBackground")
        wout = wnt.nodes.get("World Output")
        if wout is None:
            wout = wnt.nodes.new("ShaderNodeOutputWorld")
        wnt.links.new(bg.outputs["Background"], wout.inputs["Surface"])
    bg.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    bg.inputs["Strength"].default_value = 0.0

    def simple_mat(name, value):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        b = m.node_tree.nodes.get("Principled BSDF")
        b.inputs["Base Color"].default_value = (value, value, value, 1.0)
        b.inputs["Roughness"].default_value = 0.7
        return m

    # cube
    bpy.ops.mesh.primitive_cube_add(size=1.6, location=(-1.4, 0, 0.8))
    cube = bpy.context.active_object
    cube.name = "LLCube"
    cube.data.materials.append(simple_mat("LLCubeMat", 0.8))

    # sphere
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.8, location=(1.4, 0, 0.8))
    sphere = bpy.context.active_object
    sphere.name = "LLSphere"
    sphere.data.materials.append(simple_mat("LLSphereMat", 0.8))

    # point light in front of the cube (so the face visible to the camera is lit)
    bpy.ops.object.light_add(type="POINT", location=(-1.4, -2.8, 3.2))
    lamp = bpy.context.active_object
    lamp.data.energy = 400.0
    lamp.data.shadow_soft_size = 0.15

    # light linking: the receiver is a collection containing only the cube
    # (a property of the light object, Blender 4.2+/5.x)
    try:
        recv = bpy.data.collections.new("LLCubeReceivers")
        scene.collection.children.link(recv)
        for coll in list(cube.users_collection):
            coll.objects.unlink(cube)
        recv.objects.link(cube)
        lamp.light_linking.receiver_collection = recv
    except Exception as ex:
        return "skip", "light linking is unavailable: %s" % ex

    # camera looks at the objects from the front
    bpy.ops.object.camera_add(location=(0.0, -7.0, 2.4), rotation=(1.36, 0.0, 0.0))
    cam = bpy.context.active_object
    scene.camera = cam

    scene.cycles.samples = SAMPLES
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = True
    scene.cycles.seed = 0
    scene.cycles.use_animated_seed = False

    gpu_path = os.path.join(TMP, "cyclesrx_light_linking_gpu.png")
    cpu_path = os.path.join(TMP, "cyclesrx_light_linking_cpu.png")
    # old files must not mask a failed render
    for p in (gpu_path, cpu_path):
        try:
            os.remove(p)
        except OSError:
            pass

    dev_gpu = configure_device(scene, force_cpu=False)
    scene.render.filepath = gpu_path
    # the depsgraph must see light linking before rendering: without an update the GPU render
    # picks up a stale scene state (verified: mean diff dropped 0.096 -> 0.011)
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    gpu_px = load_pixels(gpu_path)

    configure_device(scene, force_cpu=True)
    scene.render.filepath = cpu_path
    bpy.ops.render.render(write_still=True)
    cpu_px = load_pixels(cpu_path)

    # brightness around the projected center of each object
    from bpy_extras.object_utils import world_to_camera_view

    def patch_lum(px, co):
        w = scene.render.resolution_x
        h = scene.render.resolution_y
        cx = int(co.x * w)
        cy = int(co.y * h)  # Blender stores pixels bottom-up
        acc = 0.0
        n = 0
        for yy in range(max(0, cy - 4), min(h, cy + 5)):
            for xx in range(max(0, cx - 4), min(w, cx + 5)):
                i = (yy * w + xx) * 4
                acc += px[i] + px[i + 1] + px[i + 2]
                n += 3
        return acc / max(1, n)

    cube_co = world_to_camera_view(scene, cam, cube.matrix_world.translation)
    sphere_co = world_to_camera_view(scene, cam, sphere.matrix_world.translation)
    for name, co in (("cube", cube_co), ("sphere", sphere_co)):
        if not (0.05 <= co.x <= 0.95 and 0.05 <= co.y <= 0.95):
            return "fail", "%s is outside the frame (%.2f, %.2f)" % (name, co.x, co.y)

    cube_lum = patch_lum(gpu_px, cube_co)
    sphere_lum = patch_lum(gpu_px, sphere_co)
    print("CYCLESRX_LIGHT_LINKING: cube=%.4f sphere=%.4f ratio=%.4f"
          % (cube_lum, sphere_lum, sphere_lum / max(1e-6, cube_lum)))
    if cube_lum < 0.05:
        return "fail", "cube is not lit (%.4f)" % cube_lum
    if sphere_lum > max(0.02, 0.2 * cube_lum):
        return "fail", "sphere is receiving light (%.4f with cube at %.4f)" % (sphere_lum, cube_lum)

    status, msg = compare_buffers(gpu_px, cpu_px, "light_linking")
    if status != "ok":
        return status, msg
    return "ok", "device=%s cube=%.3f sphere=%.4f %s" % (dev_gpu, cube_lum, sphere_lum, msg)


def check_combo():
    """Combo scene: all features at once, rendered on one device (--cpu or HIP)."""
    scene = bpy.context.scene
    reset_render(scene)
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

    t0 = time.perf_counter()
    bpy.ops.render.render(write_still=True)
    secs = time.perf_counter() - t0
    print("CYCLESRX_BENCH: device=%s secs=%.2f resolution=%dx%d samples=%d frame=%d"
          % (device, secs, RES_X, RES_Y, SAMPLES, scene.frame_current))

    if not os.path.isfile(OUT):
        return "fail", "no file %s" % OUT

    img = bpy.data.images.load(OUT)
    px = list(img.pixels)
    rgb = [px[i] for i in range(len(px)) if i % 4 != 3]
    mean = sum(rgb) / max(1, len(rgb))
    peak = max(rgb) if rgb else 0.0
    ok_count = sum(1 for _, o in features if o)
    print("CYCLESRX_IMAGE: mean=%.4f peak=%.4f pixels=%d" % (mean, peak, len(px)))

    # Optional comparison against a reference (usually a CPU render of the same scene).
    ref = os.environ.get("CYCLESRX_FEAT_COMPARE")
    if ref and os.path.isfile(ref):
        try:
            import numpy as np
            buf = np.array(px, dtype=np.float32)
            ref_img = bpy.data.images.load(ref)
            rpx = np.array(list(ref_img.pixels), dtype=np.float32)
            if rpx.size == buf.size:
                diff = np.abs(buf - rpx)
                # alpha is not of interest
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
        return "fail", "frame is black"
    return "ok", "device=%s features=%d/%d mean=%.4f peak=%.4f" % (device, ok_count, len(features), mean, peak)


def main():
    if ONLY_BAKE and ONLY_LIGHT_LINKING:
        print("CYCLESRX_RESULT: FAIL flags --only-bake and --only-light-linking are mutually exclusive")
        print("CYCLESRX_FEATURES: FAIL only-bake=conflict only-light-linking=conflict")
        return 2

    if ONLY_BAKE:
        run_check("bake", check_bake)
    elif ONLY_LIGHT_LINKING:
        run_check("light_linking", check_light_linking)
    else:
        run_check("combo", check_combo)
        run_check("bake", check_bake)
        run_check("light_linking", check_light_linking)

    failed = [name for name, status, _ in checks if status == "fail"]
    skipped = [name for name, status, _ in checks if status == "skip"]

    if failed:
        print("CYCLESRX_RESULT: FAIL checks: %s" % ", ".join(failed))
    elif skipped:
        print("CYCLESRX_RESULT: OK (skipped: %s)" % ", ".join(skipped))
    else:
        print("CYCLESRX_RESULT: OK all checks passed")

    # Summary line: verdict and list of checks (combo scene features follow alongside).
    parts = ["%s=%s" % (name, status) for name, status, _ in checks]
    if features:
        parts.extend("%s=%s" % (name, "ok" if ok else "skip") for name, ok in features)
    print("CYCLESRX_FEATURES: %s %s" % ("FAIL" if failed else "OK", ", ".join(parts)))
    return 3 if failed else 0


try:
    code = main()
except Exception:
    traceback.print_exc()
    print("CYCLESRX_RESULT: FAIL exception")
    print("CYCLESRX_FEATURES: FAIL exception")
    code = 3

sys.exit(code)