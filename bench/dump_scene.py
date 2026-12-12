"""Print scene settings in a stable form so two .blend files can be compared."""
import sys

import bpy

groups = {
    "cycles": bpy.context.scene.cycles,
    "render": bpy.context.scene.render,
    "view": bpy.context.scene.view_settings,
    "display": bpy.context.scene.display,
}
for name, obj in groups.items():
    for prop in dir(obj):
        if prop.startswith("_") or prop in ("rna_type", "bl_rna"):
            continue
        try:
            val = getattr(obj, prop)
        except Exception:
            continue
        if callable(val):
            continue
        if isinstance(val, bpy.types.ID):
            val = val.name
        if isinstance(val, (str, int, float, bool, tuple, list)) or val is None:
            print("%s.%s = %r" % (name, prop, val))
