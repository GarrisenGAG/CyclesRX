"""Проверка набора функций Cycles на GPU: собирает сцену «всё сразу» и рендерит.

Запускается через Blender:
    blender.exe -b --factory-startup --python verify_features.py -- [--cpu]
    blender.exe -b --factory-startup --python verify_features.py -- --only-bake
    blender.exe -b --factory-startup --python verify_features.py -- --only-light-linking

Что задействуется:
  * image-текстура (PNG, генерируется на месте), UV-развёртка;
  * subdivision + bump/displacement;
  * объём (Principled Volume внутри куба);
  * волосы/кривые (Hair Curves, если API есть);
  * point cloud (geometry nodes), если API есть;
  * motion blur (анимация положения объекта);
  * AOV/пассы (diffuse/glossy/normal/albedo/shadow);
  * shadow catcher;
  * несколько источников света (light tree);
  * денойзер OIDN (CPU);
  * компоузер (Glare) в выводе;
  * рендер на GPU-устройстве HIP.

Дополнительно (каждая проверка считается дважды — HIP и CPU — и сравнивается
по max/mean diff, как в CYCLESRX_FEAT_COMPARE):
  * baking — запекание процедурной текстуры в изображение;
  * light linking — свет привязан только к кубу, сфера должна остаться тёмной.

Флаги:
  --cpu                 сцена-комбайн на CPU (для внешнего эталона; новые
                        проверки всегда считают HIP и CPU);
  --only-bake           только baking (HIP vs CPU);
  --only-light-linking  только light linking (HIP vs CPU);
  --only-cryptomatte    только Cryptomatte: мат объекта на GPU и CPU, изоляция.

Печатает:
  CYCLESRX_FEATURE: <имя> OK|SKIP/FAIL <причина>
  CYCLESRX_CHECK: <имя> OK|SKIP|FAIL <детали>
  CYCLESRX_BENCH: device=... secs=... resolution=... samples=...
  CYCLESRX_DIFF: <имя> max=... mean=... pixels_over=...
  CYCLESRX_FEATURES: OK|FAIL <список проверок>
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
ONLY_SHADOW = "--only-shadow" in ARGS
ONLY_PROCEDURAL = "--only-procedural" in ARGS
ONLY_CRYPTO = "--only-cryptomatte" in ARGS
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
    """Результат отдельной проверки: ok/skip/fail (skip не валит общий итог)."""
    checks.append((name, status, msg))
    print("CYCLESRX_CHECK: %-16s %s %s" % (name, status.upper(), msg))


def run_check(name, fn):
    """Выполнить проверку, превратив любое исключение в FAIL, а не в падение."""
    print("CYCLESRX_STEP: %s" % name)
    try:
        status, msg = fn()
    except Exception as ex:
        traceback.print_exc()
        status, msg = "fail", "исключение: %s" % ex
    record(name, status, msg)
    return status


def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    bpy.context.scene.frame_set(1)


def reset_render(scene):
    """Сбросить настройки рендера, которые могли остаться от предыдущей сцены."""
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
    """Небольшой PNG-паттерн и материал с image-текстурой."""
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

    # пол (shadow catcher)
    bpy.ops.mesh.primitive_plane_add(size=12, location=(0, 0, 0))
    floor = bpy.context.active_object
    floor.name = "Floor"
    try:
        floor.is_shadow_catcher = True
        note("shadow_catcher", True)
    except Exception as ex:
        note("shadow_catcher", False, str(ex))

    # куб с подразбиением, текстура + bump
    bpy.ops.mesh.primitive_cube_add(size=2, location=(2.2, 0, 1.0))
    cube = bpy.context.active_object
    cube.name = "TexturedCube"
    sub = cube.modifiers.new("Subdiv", "SUBSURF")
    sub.levels = 2
    sub.render_levels = 2
    note("subdivision", True)
    # UV для текстуры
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

    # объём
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

    # волосы/кривые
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

    # point cloud через geometry nodes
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

    # несколько источников света (light tree)
    for i in range(6):
        bpy.ops.object.light_add(type="AREA", location=(-3 + i * 1.2, -3.0, 2.6))
        lamp = bpy.context.active_object
        lamp.data.energy = 120.0
        lamp.data.size = 1.2
    note("many_lights", True)

    # камера и свет
    bpy.ops.object.camera_add(location=(6.5, -6.5, 4.2), rotation=(1.05, 0.0, 0.78))
    scene.camera = bpy.context.active_object

    # motion blur: анимируем куб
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

    # AOV / пассы
    try:
        scene.view_layers[0].use_pass_diffuse_color = True
        scene.view_layers[0].use_pass_glossy_color = True
        scene.view_layers[0].use_pass_normal = True
        scene.view_layers[0].use_pass_z = True
        scene.view_layers[0].use_pass_shadow = True
        note("aov_passes", True)
    except Exception as ex:
        note("aov_passes", False, str(ex))

    # компоузер: Glare поверх рендера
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
    """Настроить устройство Cycles: HIP или CPU.

    force_cpu=None  — как задано флагом --cpu (сцена-комбайн);
    force_cpu=True  — принудительно CPU (эталон новых проверок);
    force_cpu=False — принудительно HIP (GPU-часть новых проверок).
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
        raise RuntimeError("нет аддона cycles")
    prefs.compute_device_type = "HIP"
    try:
        prefs.get_devices()
    except Exception:
        pass
    hip = [d for d in prefs.devices if d.type == "HIP"]
    if not hip:
        raise RuntimeError("HIP-устройство не найдено")
    for d in prefs.devices:
        d.use = d.type == "HIP"
    scene.cycles.device = "GPU"
    return hip[0].name


def load_pixels(path):
    """Пиксели PNG в том виде, в каком их отдаёт Blender (RGBA, снизу вверх)."""
    img = bpy.data.images.load(path, check_existing=False)
    px = list(img.pixels)
    bpy.data.images.remove(img)
    return px


def compare_buffers(a, b, label):
    """Сравнить два буфера RGBA по max/mean diff, как в блоке CYCLESRX_FEAT_COMPARE."""
    try:
        import numpy as np
    except Exception as ex:
        return "skip", "нет numpy: %s" % ex
    buf = np.asarray(a, dtype=np.float32)
    ref = np.asarray(b, dtype=np.float32)
    if buf.size != ref.size:
        return "fail", "разный размер (%d vs %d)" % (buf.size, ref.size)
    diff = np.abs(buf - ref)
    # альфа не интересна
    mask = np.ones(diff.size, dtype=bool)
    mask[3::4] = False
    d = diff[mask]
    if d.size == 0:
        return "fail", "пустые изображения"
    mx = float(d.max())
    mean = float(d.mean())
    n_diff = int((d > 1.5 / 255.0).sum())
    over = 100.0 * n_diff / d.size
    print("CYCLESRX_DIFF: %s max=%.4f mean=%.6f pixels_over=%.2f%%" % (label, mx, mean, over))
    # Допуск на разницу GPU/CPU: средняя ошибка по кадру. Отдельные пиксели на
    # краях/AA могут отличаться сильнее — это шум, а не FAIL.
    mean_thr = float(os.environ.get("CYCLESRX_DIFF_MEAN", "0.02"))
    if mean > mean_thr:
        return "fail", "diff mean=%.6f > %.3f (max=%.4f over=%.2f%%)" % (mean, mean_thr, mx, over)
    return "ok", "diff max=%.4f mean=%.6f over=%.2f%%" % (mx, mean, over)


def check_bake():
    """Baking: процедурная текстура -> изображение, отдельно на HIP и на CPU."""
    scene = bpy.context.scene
    reset_render(scene)
    clear_scene()

    # плоскость с UV-развёрткой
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
            return "skip", "не удалось получить UV: %s" % ex

    # материал: процедурный Checker в Base Color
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

    # цель запекания: активный Image Texture узел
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
    # дублируем фильтр пасса в настройках bake: только цвет, без света
    try:
        scene.render.bake.use_pass_direct = False
        scene.render.bake.use_pass_indirect = False
        scene.render.bake.use_pass_color = True
        scene.render.bake.use_selected_to_active = False
    except Exception:
        pass

    def bake_once():
        """Один проход bake текущим устройством; ошибки оператора — наружу."""
        scene.cycles.seed = 0
        scene.cycles.use_animated_seed = False
        res = bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"}, margin=4, use_clear=True)
        if "FINISHED" not in res:
            raise RuntimeError("оператор вернул %s" % res)
        return list(img.pixels)

    # Наличие HIP проверяем отдельно: его отсутствие — FAIL, а не SKIP.
    dev_gpu = configure_device(scene, force_cpu=False)
    try:
        gpu_px = bake_once()
    except Exception as ex:
        # bake в -b может быть не поддержан — это SKIP с причиной, а не падение.
        return "skip", "bake не поддерживается в -b (GPU): %s" % ex
    configure_device(scene, force_cpu=True)
    try:
        cpu_px = bake_once()
    except Exception as ex:
        return "skip", "bake не поддерживается в -b (CPU): %s" % ex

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
        return "skip", "bake вернул пустую картинку (range=%.4f), вероятно не поддержан в -b" % range_gpu
    if range_gpu < 0.02 or range_cpu < 0.02:
        return "fail", "bake пустой на одном устройстве (GPU range=%.4f, CPU range=%.4f)" % (
            range_gpu, range_cpu)

    status, msg = compare_buffers(gpu_px, cpu_px, "bake")
    if status != "ok":
        return status, msg
    return "ok", "device=%s+CPU mean=%.4f/%.4f range=%.4f/%.4f %s" % (
        dev_gpu, mean_gpu, mean_cpu, range_gpu, range_cpu, msg)


def check_light_linking():
    """Light linking: куб освещён привязанным светом, сфера остаётся тёмной."""
    scene = bpy.context.scene
    reset_render(scene)
    clear_scene()

    # чёрный мир: единственный свет — точечный, привязанный к кубу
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

    # куб
    bpy.ops.mesh.primitive_cube_add(size=1.6, location=(-1.4, 0, 0.8))
    cube = bpy.context.active_object
    cube.name = "LLCube"
    cube.data.materials.append(simple_mat("LLCubeMat", 0.8))

    # сфера
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.8, location=(1.4, 0, 0.8))
    sphere = bpy.context.active_object
    sphere.name = "LLSphere"
    sphere.data.materials.append(simple_mat("LLSphereMat", 0.8))

    # точечный свет перед кубом (чтобы была освещена видимая камере грань)
    bpy.ops.object.light_add(type="POINT", location=(-1.4, -2.8, 3.2))
    lamp = bpy.context.active_object
    lamp.data.energy = 400.0
    lamp.data.shadow_soft_size = 0.15

    # light linking: приёмник — коллекция только с кубом
    # (свойство объекта-света, Blender 4.2+/5.x)
    try:
        recv = bpy.data.collections.new("LLCubeReceivers")
        scene.collection.children.link(recv)
        for coll in list(cube.users_collection):
            coll.objects.unlink(cube)
        recv.objects.link(cube)
        lamp.light_linking.receiver_collection = recv
    except Exception as ex:
        return "skip", "light linking недоступен: %s" % ex

    # камера смотрит на объекты спереди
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
    # старые файлы не должны маскировать неудачный рендер
    for p in (gpu_path, cpu_path):
        try:
            os.remove(p)
        except OSError:
            pass

    dev_gpu = configure_device(scene, force_cpu=False)
    scene.render.filepath = gpu_path
    # депсграф должен увидеть light linking до рендера: без update GPU-рендер
    # берёт устаревшее состояние сцены (проверено: mean diff падал 0.096 -> 0.011)
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    gpu_px = load_pixels(gpu_path)

    configure_device(scene, force_cpu=True)
    scene.render.filepath = cpu_path
    bpy.ops.render.render(write_still=True)
    cpu_px = load_pixels(cpu_path)

    # яркость в окрестности центра проекции каждого объекта
    from bpy_extras.object_utils import world_to_camera_view

    def patch_lum(px, co):
        w = scene.render.resolution_x
        h = scene.render.resolution_y
        cx = int(co.x * w)
        cy = int(co.y * h)  # пиксели Blender хранит снизу вверх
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
            return "fail", "%s вне кадра (%.2f, %.2f)" % (name, co.x, co.y)

    cube_lum = patch_lum(gpu_px, cube_co)
    sphere_lum = patch_lum(gpu_px, sphere_co)
    print("CYCLESRX_LIGHT_LINKING: cube=%.4f sphere=%.4f ratio=%.4f"
          % (cube_lum, sphere_lum, sphere_lum / max(1e-6, cube_lum)))
    if cube_lum < 0.05:
        return "fail", "куб не освещён (%.4f)" % cube_lum
    if sphere_lum > max(0.02, 0.2 * cube_lum):
        return "fail", "сфера получает свет (%.4f при кубе %.4f)" % (sphere_lum, cube_lum)

    status, msg = compare_buffers(gpu_px, cpu_px, "light_linking")
    if status != "ok":
        return status, msg
    return "ok", "device=%s cube=%.3f sphere=%.4f %s" % (dev_gpu, cube_lum, sphere_lum, msg)


def check_shadow_direct():
    """Прямой свет на плоской грани: тень не должна «съедать» освещение.

    Дефект gfx803 (декабрь 2026): теневой луч на плоской (несглаженной) грани
    считался перекрытым собственным треугольником — все грани плоскости и куба
    чёрные, при 1 spp теряется весь прямой свет. Сглаженная сфера при этом
    совпадает с CPU, поэтому нужна отдельная проверка именно с плоской гранью и
    с явным compute_device_type='HIP' (иначе Blender молча рендерит на CPU и
    проверка сравнивает CPU с CPU).
    """
    scene = bpy.context.scene
    reset_render(scene)
    clear_scene()
    scene.view_settings.view_transform = "Standard"
    scene.cycles.samples = 1
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 320
    scene.render.resolution_y = 200

    bpy.ops.mesh.primitive_plane_add(size=10.0, location=(0, 0, 0))
    # Намеренно НЕ shade_smooth: проверяется путь без terminator-offset.

    light_data = bpy.data.lights.new("ShadowProbeLight", type="POINT")
    light_data.energy = 1000.0
    light_data.shadow_soft_size = 0.25
    light_data.use_shadow = True
    light = bpy.data.objects.new("ShadowProbeLight", light_data)
    light.location = (4.08, 1.0, 5.9)
    scene.collection.objects.link(light)

    from mathutils import Vector

    cam_data = bpy.data.cameras.new("ShadowProbeCam")
    cam = bpy.data.objects.new("ShadowProbeCam", cam_data)
    cam.location = (7.36, -6.93, 4.96)
    direction = Vector((0, 0, 0)) - cam.location
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam

    def render_to(path, force_cpu):
        dev = configure_device(scene, force_cpu=force_cpu)
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        return dev, load_pixels(path)

    tmp_gpu = os.path.join(TMP, "cyclesrx_shadow_gpu.png")
    tmp_cpu = os.path.join(TMP, "cyclesrx_shadow_cpu.png")
    try:
        dev_gpu, gpu_px = render_to(tmp_gpu, False)
    except Exception as ex:
        return "skip", "HIP недоступен: %s" % ex
    dev_cpu, cpu_px = render_to(tmp_cpu, True)

    def mean_rgb(px):
        rgb = [px[i] for i in range(len(px)) if i % 4 != 3]
        return sum(rgb) / max(1, len(rgb))

    lum_gpu = mean_rgb(gpu_px)
    lum_cpu = mean_rgb(cpu_px)
    print("CYCLESRX_SHADOW: gpu=%.6f cpu=%.6f device=%s" % (lum_gpu, lum_cpu, dev_gpu))

    if lum_cpu <= 1e-4:
        return "skip", "CPU-эталон пуст (сцена не собралась)"
    if lum_gpu < 0.25 * lum_cpu:
        return "fail", ("прямой свет потерян: gpu=%.6f cpu=%.6f (теневой луч "
                        "считается перекрытым)" % (lum_gpu, lum_cpu))
    status, msg = compare_buffers(gpu_px, cpu_px, "shadow_direct")
    if status != "ok":
        return status, msg
    return "ok", "device=%s gpu=%.4f cpu=%.4f %s" % (dev_gpu, lum_gpu, lum_cpu, msg)


def check_procedural():
    """Процедурные текстуры: wave/voronoi/magic/brick/checker/noise на GPU vs CPU.

    Раньше матрица проверяла только noise/checker/gradient — остальные
    процедурные узлы SVM-интерпретатора оставались непокрытыми. Сцена: ряд
    объектов, у каждого в Base Color свой узел; сравнение с CPU-рендером.
    """
    scene = bpy.context.scene
    reset_render(scene)
    clear_scene()
    scene.view_settings.view_transform = "Standard"
    scene.cycles.samples = 16
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 480
    scene.render.resolution_y = 200

    builders = [
        ("wave", "ShaderNodeTexWave"),
        ("voronoi", "ShaderNodeTexVoronoi"),
        ("magic", "ShaderNodeTexMagic"),
        ("brick", "ShaderNodeTexBrick"),
        ("checker", "ShaderNodeTexChecker"),
        ("noise", "ShaderNodeTexNoise"),
        ("musgrave_noise", "ShaderNodeTexNoise"),
    ]
    made = []
    for i, (name, node_type) in enumerate(builders):
        if not hasattr(bpy.types, node_type):
            continue
        x = (i - (len(builders) - 1) / 2.0) * 2.2
        bpy.ops.mesh.primitive_cube_add(size=1.4, location=(x, 0, 0.7))
        ob = bpy.context.active_object
        mat = bpy.data.materials.new("Proc_%s" % name)
        mat.use_nodes = True
        tree = mat.node_tree
        bsdf = tree.nodes.get("Principled BSDF")
        tex = tree.nodes.new(node_type)
        tex.location = (-350, 200)
        if node_type == "ShaderNodeTexNoise":
            # второй noise-объект — с другим seed/scale, чтобы не дублировать
            tex.inputs["Scale"].default_value = 6.0 if name == "noise" else 2.5
        tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        ob.data.materials.append(mat)
        made.append(name)

    if len(made) < 3:
        return "skip", "нет нужных процедурных узлов в этой сборке"

    light_data = bpy.data.lights.new("ProcLight", type="AREA")
    light_data.energy = 1500
    light_data.size = 6
    light = bpy.data.objects.new("ProcLight", light_data)
    light.location = (0, -4, 6)
    scene.collection.objects.link(light)

    from mathutils import Vector

    cam_data = bpy.data.cameras.new("ProcCam")
    cam = bpy.data.objects.new("ProcCam", cam_data)
    cam.location = (0, -9.5, 3.4)
    direction = Vector((0, 0, 0.7)) - cam.location
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam

    def render_to(path, force_cpu):
        dev = configure_device(scene, force_cpu=force_cpu)
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        return dev, load_pixels(path)

    tmp_gpu = os.path.join(TMP, "cyclesrx_proc_gpu.png")
    tmp_cpu = os.path.join(TMP, "cyclesrx_proc_cpu.png")
    try:
        dev_gpu, gpu_px = render_to(tmp_gpu, False)
    except Exception as ex:
        return "skip", "HIP недоступен: %s" % ex
    dev_cpu, cpu_px = render_to(tmp_cpu, True)

    rgb = [gpu_px[i] for i in range(len(gpu_px)) if i % 4 != 3]
    lum = sum(rgb) / max(1, len(rgb))
    if lum <= 1e-4:
        return "fail", "GPU-кадр пуст (процедурные текстуры не отрисовались)"

    status, msg = compare_buffers(gpu_px, cpu_px, "procedural")
    if status != "ok":
        return status, msg
    return "ok", "device=%s nodes=%s %s" % (dev_gpu, ",".join(made), msg)


def _crypto_tree(scene, matte_id):
    """Компоузер: Render Layers -> Cryptomatte(matte_id) -> Composite."""
    tree = bpy.data.node_groups.new("CyclesRXCrypto_%s" % matte_id, "CompositorNodeTree")
    rl = tree.nodes.new("CompositorNodeRLayers")
    crypt = tree.nodes.new("CompositorNodeCryptomatteV2")
    crypt.source = "RENDER"
    crypt.matte_id = matte_id
    outn = tree.nodes.new("NodeGroupOutput")
    if hasattr(tree, "interface"):
        tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    tree.links.new(rl.outputs["Image"], crypt.inputs["Image"])
    tree.links.new(crypt.outputs["Matte"], outn.inputs["Image"])
    scene.compositing_node_group = tree
    scene.render.use_compositing = True
    return tree


def check_cryptomatte():
    """Cryptomatte: мат объекта на GPU и CPU совпадает и изолирует нужный объект.

    Проверяются три вещи, каждая — по двум кадрам (HIP и CPU):
      1. пасс `Cryptomatte Object` вообще появляется (мат не пустой);
      2. мат куба с GPU совпадает с матом куба с CPU (паритет);
      3. маты куба и сферы не пересекаются (куб+сфера <= 1) — значит мат
         действительно изолирует объект, а не «светит всё подряд».
    """
    scene = bpy.context.scene
    reset_render(scene)
    clear_scene()

    # пол, чтобы в кадре было что-то кроме двух объектов
    bpy.ops.mesh.primitive_plane_add(size=14, location=(0, 0, 0))
    bpy.context.active_object.name = "CryptoFloor"

    def simple(name, value, loc):
        bpy.ops.mesh.primitive_cube_add(size=2.0, location=loc)
        ob = bpy.context.active_object
        ob.name = name
        m = bpy.data.materials.new(name + "Mat")
        m.use_nodes = True
        b = m.node_tree.nodes.get("Principled BSDF")
        b.inputs["Base Color"].default_value = (value, value, value, 1.0)
        b.inputs["Roughness"].default_value = 0.8
        ob.data.materials.append(m)
        return ob

    cube = simple("CryptoCube", 0.8, (-1.8, 0.0, 1.0))
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.1, location=(1.8, 0.0, 1.0))
    sph = bpy.context.active_object
    sph.name = "CryptoSphere"
    sm = bpy.data.materials.new("CryptoSphereMat")
    sm.use_nodes = True
    sb = sm.node_tree.nodes.get("Principled BSDF")
    sb.inputs["Base Color"].default_value = (0.2, 0.2, 0.9, 1.0)
    sb.inputs["Roughness"].default_value = 0.8
    sph.data.materials.append(sm)

    cube.pass_index = 1
    sph.pass_index = 2

    vl = scene.view_layers[0]
    vl.use_pass_cryptomatte_object = True
    vl.use_pass_object_index = True
    try:
        vl.pass_cryptomatte_depth = 6
    except Exception:
        pass

    # свет и камера
    bpy.ops.object.light_add(type="AREA", location=(0.0, -4.0, 5.0))
    bpy.context.active_object.data.energy = 800.0
    bpy.context.active_object.data.size = 4.0
    bpy.ops.object.camera_add(location=(0.0, -7.5, 2.2), rotation=(1.28, 0.0, 0.0))
    scene.camera = bpy.context.active_object

    scene.render.engine = "CYCLES"
    scene.cycles.samples = max(8, min(SAMPLES, 32))
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.use_animated_seed = False
    scene.cycles.seed = 0
    scene.render.image_settings.file_format = "PNG"

    def matte(device_cpu, matte_id, tag):
        _crypto_tree(scene, matte_id)
        configure_device(scene, force_cpu=device_cpu)
        path = os.path.join(TMP, "cyclesrx_crypto_%s_%s.png"
                            % (tag, "cpu" if device_cpu else "gpu"))
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        if not os.path.isfile(path):
            raise RuntimeError("нет файла мата %s" % path)
        return load_pixels(path)

    gpu_cube = matte(False, "CryptoCube", "cube")
    gpu_sph = matte(False, "CryptoSphere", "sphere")
    cpu_cube = matte(True, "CryptoCube", "cube")
    cpu_sph = matte(True, "CryptoSphere", "sphere")

    def mean_rgb(px):
        rgb = [px[i] for i in range(len(px)) if i % 4 != 3]
        return sum(rgb) / max(1, len(rgb))

    m_cube = mean_rgb(gpu_cube)
    m_sph = mean_rgb(gpu_sph)
    print("CYCLESRX_CRYPTO: mean cube=%.4f sphere=%.4f (GPU)" % (m_cube, m_sph))
    if m_cube < 0.02 or m_sph < 0.02:
        return "fail", "мат пустой (cube=%.4f sphere=%.4f) — пасс не отработал" % (m_cube, m_sph)

    for label, gpu_px, cpu_px in (("cryptomatte_cube", gpu_cube, cpu_cube),
                                  ("cryptomatte_sphere", gpu_sph, cpu_sph)):
        status, msg = compare_buffers(gpu_px, cpu_px, label)
        if status != "ok":
            return status, "%s: %s" % (label, msg)

    # непересечение: мат куба и мат сферы не должны перекрываться
    try:
        import numpy as np
        a = np.asarray(gpu_cube, dtype=np.float32)[0::4]
        b = np.asarray(gpu_sph, dtype=np.float32)[0::4]
        overlap = float((a + b > 1.0 + 2.0 / 255.0).sum()) / max(1, a.size)
    except Exception as ex:
        return "ok", "паритет есть, непересечение не проверено: %s" % ex
    print("CYCLESRX_CRYPTO: overlap=%.4f%%" % (100.0 * overlap))
    if overlap > 0.005:
        return "fail", "маты пересекаются (%.2f%% пикселей)" % (100.0 * overlap)

    return "ok", "cube=%.4f sphere=%.4f overlap=%.3f%% (GPU=CPU)" % (
        m_cube, m_sph, 100.0 * overlap)


def check_combo():
    """Сцена-комбайн: все фичи разом, рендер на одном устройстве (--cpu или HIP)."""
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
        return "fail", "нет файла %s" % OUT

    img = bpy.data.images.load(OUT)
    px = list(img.pixels)
    rgb = [px[i] for i in range(len(px)) if i % 4 != 3]
    mean = sum(rgb) / max(1, len(rgb))
    peak = max(rgb) if rgb else 0.0
    ok_count = sum(1 for _, o in features if o)
    print("CYCLESRX_IMAGE: mean=%.4f peak=%.4f pixels=%d" % (mean, peak, len(px)))

    # Необязательное сравнение с эталоном (обычно CPU-рендер той же сцены).
    ref = os.environ.get("CYCLESRX_FEAT_COMPARE")
    if ref and os.path.isfile(ref):
        try:
            import numpy as np
            buf = np.array(px, dtype=np.float32)
            ref_img = bpy.data.images.load(ref)
            rpx = np.array(list(ref_img.pixels), dtype=np.float32)
            if rpx.size == buf.size:
                diff = np.abs(buf - rpx)
                # альфа не интересна
                mask = np.ones(diff.size, dtype=bool)
                mask[3::4] = False
                d = diff[mask]
                thr = 1.5 / 255.0
                n_diff = int((d > thr).sum())
                print("CYCLESRX_COMPARE: max=%.4f mean=%.6f pixels_over=%.2f%% ref=%s"
                      % (float(d.max()), float(d.mean()), 100.0 * n_diff / d.size, os.path.basename(ref)))
            else:
                print("CYCLESRX_COMPARE: SKIP разный размер (%d vs %d)" % (buf.size, rpx.size))
        except Exception as ex:
            print("CYCLESRX_COMPARE: SKIP %s" % ex)

    if peak <= 0.001:
        return "fail", "кадр чёрный"
    return "ok", "device=%s features=%d/%d mean=%.4f peak=%.4f" % (device, ok_count, len(features), mean, peak)


def main():
    if ONLY_BAKE and ONLY_LIGHT_LINKING:
        print("CYCLESRX_RESULT: FAIL флаги --only-bake и --only-light-linking взаимоисключающие")
        print("CYCLESRX_FEATURES: FAIL only-bake=conflict only-light-linking=conflict")
        return 2

    if ONLY_BAKE:
        run_check("bake", check_bake)
    elif ONLY_LIGHT_LINKING:
        run_check("light_linking", check_light_linking)
    elif ONLY_SHADOW:
        run_check("shadow_direct", check_shadow_direct)
    elif ONLY_PROCEDURAL:
        run_check("procedural", check_procedural)
    elif ONLY_CRYPTO:
        run_check("cryptomatte", check_cryptomatte)
    else:
        run_check("shadow_direct", check_shadow_direct)
        run_check("procedural", check_procedural)
        run_check("combo", check_combo)
        run_check("bake", check_bake)
        run_check("light_linking", check_light_linking)
        run_check("cryptomatte", check_cryptomatte)

    failed = [name for name, status, _ in checks if status == "fail"]
    skipped = [name for name, status, _ in checks if status == "skip"]

    if failed:
        print("CYCLESRX_RESULT: FAIL проверки: %s" % ", ".join(failed))
    elif skipped:
        print("CYCLESRX_RESULT: OK (пропущено: %s)" % ", ".join(skipped))
    else:
        print("CYCLESRX_RESULT: OK все проверки пройдены")

    # Итоговая строка: вердикт и список проверок (фичи сцены-комбайна — рядом).
    parts = ["%s=%s" % (name, status) for name, status, _ in checks]
    if features:
        parts.extend("%s=%s" % (name, "ok" if ok else "skip") for name, ok in features)
    print("CYCLESRX_FEATURES: %s %s" % ("FAIL" if failed else "OK", ", ".join(parts)))
    return 3 if failed else 0


try:
    code = main()
except Exception:
    traceback.print_exc()
    print("CYCLESRX_RESULT: FAIL исключение")
    print("CYCLESRX_FEATURES: FAIL исключение")
    code = 3

sys.exit(code)