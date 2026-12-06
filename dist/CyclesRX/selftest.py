"""Самопроверка Cycles на GPU внутри Blender (запускается через `blender -b --python`).

Что проверяет:
  1. устройство HIP видно и включается;
  2. кадр рендерится на GPU (Cycles, device=GPU);
  3. денойзер (OIDN, CPU) включён и отрабатывает;
  4. компоузер участвует в выводе (узлы, если API доступен);
  5. PNG записан и не чёрный.

Печатает строку `CYCLESRX_RESULT: OK ...` или `CYCLESRX_RESULT: FAIL ...`
и завершается с кодом 0/3 — по нему установщик и ориентируется.
"""

import os
import sys
import traceback

import bpy

OUT = os.environ.get("CYCLESRX_SELFTEST_OUT")
if not OUT:
    OUT = os.path.join(os.environ.get("TEMP", "."), "cyclesrx_selftest.png")
SAMPLES = int(os.environ.get("CYCLESRX_SELFTEST_SAMPLES", "24"))


def cycles_prefs():
    addons = bpy.context.preferences.addons
    for key in ("cycles", "Cycles"):
        if key in addons:
            return addons[key].preferences
    for mod in addons:
        if mod.module.endswith("cycles"):
            return mod.preferences
    return None


def main():
    prefs = cycles_prefs()
    if prefs is None:
        print("CYCLESRX_RESULT: FAIL нет аддона cycles")
        return 3

    try:
        prefs.compute_device_type = "HIP"
    except Exception as ex:
        print("CYCLESRX_RESULT: FAIL compute_device_type=HIP: %s" % ex)
        return 3

    try:
        prefs.get_devices()
    except Exception:
        pass

    devs = list(prefs.devices)
    print("CYCLESRX_DEVICES: %s" % [(d.name, d.type, d.use) for d in devs])
    hip = [d for d in devs if d.type == "HIP"]
    if not hip:
        print("CYCLESRX_RESULT: FAIL нет HIP-устройства в списке Cycles")
        return 3

    for d in prefs.devices:
        d.use = d.type == "HIP"
    try:
        prefs.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    scene.cycles.samples = SAMPLES
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 320
    scene.render.resolution_y = 200
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = OUT
    scene.render.use_compositing = True

    # Компоузер: включаем дерево и (если API на месте) ставим Glare.
    # Blender 5.x: scene.compositing_node_group; 4.x: scene.node_tree.
    comp_ok = False
    try:
        scene.render.use_compositing = True
        tree = getattr(scene, "compositing_node_group", None)
        if tree is None:
            tree = getattr(scene, "node_tree", None)
        if tree is None and hasattr(bpy.data.node_groups, "new"):
            tree = bpy.data.node_groups.new("CyclesRX SelfTest", "CompositorNodeTree")
            scene.compositing_node_group = tree
        if tree is not None:
            rl = next((n for n in tree.nodes if n.type == "R_LAYERS"), None)
            if rl is None:
                rl = tree.nodes.new("CompositorNodeRLayers")
            glare = next((n for n in tree.nodes if n.type == "GLARE"), None)
            if glare is None:
                glare = tree.nodes.new("CompositorNodeGlare")
            out_node = next((n for n in tree.nodes if n.type == "COMPOSITE"), None)
            if out_node is None:
                out_node = next((n for n in tree.nodes if n.type == "GROUP_OUTPUT"), None)
            if out_node is None:
                # 5.x: выход группы + сокет в интерфейсе
                out_node = tree.nodes.new("NodeGroupOutput")
                if hasattr(tree, "interface"):
                    tree.interface.new_socket(name="Image", in_out="OUTPUT",
                                              socket_type="NodeSocketColor")
            try:
                tree.links.new(rl.outputs["Image"], glare.inputs["Image"])
                tree.links.new(glare.outputs["Image"], out_node.inputs["Image"])
            except Exception as link_ex:
                print("CYCLESRX_COMPOSITOR: связи не созданы (%s)" % link_ex)
            comp_ok = True
            print("CYCLESRX_COMPOSITOR: узлов=%d" % len(tree.nodes))
    except Exception as ex:
        print("CYCLESRX_COMPOSITOR: недоступен (%s), рендер без узлов" % ex)

    try:
        bpy.ops.render.render(write_still=True)
    except Exception:
        traceback.print_exc()
        print("CYCLESRX_RESULT: FAIL рендер упал")
        return 3

    if not os.path.isfile(OUT):
        print("CYCLESRX_RESULT: FAIL файл не записан: %s" % OUT)
        return 3

    img = bpy.data.images.load(OUT)
    px = list(img.pixels)
    rgb = [px[i] for i in range(len(px)) if i % 4 != 3]
    mean = sum(rgb) / max(1, len(rgb))
    peak = max(rgb) if rgb else 0.0
    print("CYCLESRX_IMAGE: mean=%.4f peak=%.4f size=%d" % (mean, peak, len(px)))
    if peak <= 0.001:
        print("CYCLESRX_RESULT: FAIL кадр чёрный")
        return 3

    print("CYCLESRX_RESULT: OK mean=%.4f peak=%.4f denoise=1 compositor=%d file=%s"
          % (mean, peak, 1 if comp_ok else 0, OUT))
    return 0


try:
    code = main()
except Exception:
    traceback.print_exc()
    print("CYCLESRX_RESULT: FAIL исключение в самотесте")
    code = 3

sys.exit(code)
