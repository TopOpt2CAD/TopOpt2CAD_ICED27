# Benchmarks

Four topology optimization results adapted from Nana et al. (2017): `01_l_bracket`, `02_footbridge`, `03_chair` and `04_cantilever`. All lengths are in mm.

| Path | Produced by | Content |
|---|---|---|
| `stage0_input/voxels.npz` | topology optimization (input; the optimization code is not part of this repository) | `occupied` (thresholded design), `solid` (non-design voxels), `void` (outside the design space), `density`, `cutoff`, `pitch_mm`, `origin_mm` |
| `stage0_input/non_design.stl` | input | Non-design regions as a triangle mesh |
| `stage1_surface/` | `medial_skeleton.py` | `surface_raw.stl` (exact voxel boundary), `surface_mc.stl` (marching cubes), `surface.stl` (remeshed and smoothed), `samples.npz`, `report.json` |
| `stage2_mat/` | `medial_skeleton.py` | Medial skeleton: `skeleton.ply` (triangles, per-vertex `radius`), `skeleton.obj`, `mat.npz` (`vertices`, `faces`, `radii` and the unsmoothed `raw_*` arrays), `skeleton_raw.ply`, `report.json` |
| `stage3_quad_mesh/` | agent in Blender (`agent/blender/`) | `quad_volume.obj` (thickened quadrilateral skeleton) and the Blender scene `*_all.blend` |
| `stage4_cad/` | agent in Fusion (`agent/fusion/`) | CAD solid as `*_cad.step` and `*_cad.f3d` |

Supports and loads for the FE comparison are in `evaluation/load_cases/<case>.json`.

The agent received `stage2_mat/skeleton.ply` (or `mat.npz`) and `stage0_input/non_design.stl`; see the prompt at the top of each transcript in `agent/transcripts/`.
