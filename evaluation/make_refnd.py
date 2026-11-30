"""Blender (background): reference with exact non-design regions = smoothed surface.stl  UNION  stage0_input/non_design.stl.
usage: blender --background --factory-startup --python make_refnd.py -- CASE_DIR OUT_STL"""
import sys
from pathlib import Path
import bpy

case_dir, out = sys.argv[sys.argv.index("--") + 1:][:2]
Path(out).parent.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.stl_import(filepath=f"{case_dir}/stage1_surface/surface.stl")
surf = bpy.context.selected_objects[0]
bpy.ops.wm.stl_import(filepath=f"{case_dir}/stage0_input/non_design.stl")
nd = bpy.context.selected_objects[0]
for o in (surf, nd):                      # weld STL triangle soup so the exact solver sees closed manifolds
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.remove_doubles(threshold=1e-6)
    bpy.ops.object.mode_set(mode="OBJECT")
m = surf.modifiers.new("nd_union", "BOOLEAN")
m.operation, m.solver, m.object = "UNION", "EXACT", nd
bpy.ops.object.select_all(action="DESELECT")
surf.select_set(True)
bpy.context.view_layer.objects.active = surf
bpy.ops.object.modifier_apply(modifier="nd_union")
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.quads_convert_to_tris()
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.wm.stl_export(filepath=out, export_selected_objects=True, apply_modifiers=True, ascii_format=False)
print("REFND_OK", out, len(surf.data.polygons))
