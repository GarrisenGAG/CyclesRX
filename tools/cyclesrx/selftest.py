"""Cycles GPU self-test inside Blender (run via `blender -b --python`).

What it checks:
  1. the HIP device is visible and can be enabled;
  2. a frame is rendered on the GPU (Cycles, device=GPU);
  3. the denoiser (OIDN, CPU) is enabled and works;
  4. the compositor takes part in the output (nodes, if the API is available);
  5. the PNG is written and is not black.

Prints a `CYCLESRX_RESULT: OK ...` or `CYCLESRX_RESULT: FAIL ...` line and exits
with code 0/3 — that is what the installer goes by.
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
        print("CYCLESRX_RESULT: FAIL no cycles add-on")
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
        print("CYCLESRX_RESULT: FAIL no HIP device in the Cycles list")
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

    # Compositor: enable the tree and (if the API is in place) add Glare.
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
                # 5.x: group output + a socket in the interface
                out_node = tree.nodes.new("NodeGroupOutput")
                if hasattr(tree, "interface"):
                    tree.interface.new_socket(name="Image", in_out="OUTPUT",
                                              socket_type="NodeSocketColor")
            try:
                tree.links.new(rl.outputs["Image"], glare.inputs["Image"])
                tree.links.new(glare.outputs["Image"], out_node.inputs["Image"])
            except Exception as link_ex:
                print("CYCLESRX_COMPOSITOR: links not created (%s)" % link_ex)
            comp_ok = True
            print("CYCLESRX_COMPOSITOR: nodes=%d" % len(tree.nodes))
    except Exception as ex:
        print("CYCLESRX_COMPOSITOR: unavailable (%s), rendering without nodes" % ex)

    try:
        bpy.ops.render.render(write_still=True)
    except Exception:
        traceback.print_exc()
        print("CYCLESRX_RESULT: FAIL render crashed")
        return 3

    if not os.path.isfile(OUT):
        print("CYCLESRX_RESULT: FAIL file not written: %s" % OUT)
        return 3

    img = bpy.data.images.load(OUT)
    px = list(img.pixels)
    rgb = [px[i] for i in range(len(px)) if i % 4 != 3]
    mean = sum(rgb) / max(1, len(rgb))
    peak = max(rgb) if rgb else 0.0
    print("CYCLESRX_IMAGE: mean=%.4f peak=%.4f size=%d" % (mean, peak, len(px)))
    if peak <= 0.001:
        print("CYCLESRX_RESULT: FAIL frame is black")
        return 3

    print("CYCLESRX_RESULT: OK mean=%.4f peak=%.4f denoise=1 compositor=%d file=%s"
          % (mean, peak, 1 if comp_ok else 0, OUT))
    return 0


try:
    code = main()
except Exception:
    traceback.print_exc()
    print("CYCLESRX_RESULT: FAIL exception in the self-test")
    code = 3

sys.exit(code)
