# Evaluation

Finite-element comparison of three representations of each benchmark under the supports and loads adapted from Nana et al. (2017): the CAD solid (`benchmarks/<case>/stage4_cad/*.step`), the smoothed stage-1 surface with the exact non-design regions (reference, `refnd`) and the voxel model (`benchmarks/<case>/stage1_surface/surface_raw.stl`). Within each benchmark, all models are meshed with quadratic tetrahedra (C3D10, gmsh) of the same maximum size and solved with CalculiX 2.22 (one exception, see Solver).

| File | Content |
|---|---|
| `load_cases/<case>.json` | Supported and loaded CAD faces, tractions and resultant forces, E, ν and the maximum element size; the same for all three models |
| `make_refnd.py` | Blender 5.3, exact Boolean: `stage1_surface/surface.stl` ∪ `stage0_input/non_design.stl` → `refnd/raw/<case>.stl` (not versioned; `stiff.py` takes the reference volume from it) |
| `clean_union.py` | pymeshlab isotropic remeshing of that union at the stage-1 edge length (0.8× for the cantilever) to remove Boolean slivers → `refnd/<case>.stl` (included) |
| `stiff.py` | Meshing (gmsh), support and load selection, CalculiX analysis for one case and model; writes `<case>_<model>_fine.json` |
| `pysolve.py`, `signs.json` | Own solver (pyamg) for the same input deck, used above `CCX_MAX_NODES` nodes (default 300k); face-normal signs for the support and load selection |
| `driver.py` | Calls `stiff.py` for all cases with the mesh settings below |
| `results/` | The twelve results (4 benchmarks × 3 models) |
| `results_table.py` | Prints volume and compliance of all three models and the CAD/reference ratios from `results/` (or another folder given as argument) |

Mesh settings: the STL-based models (`refnd`, `voxel`) use curvature 4 and a minimum element size of 0.5 h. The reference meshes of the chair and the cantilever failed with a gmsh "overlapping facets" error at 0.5 h and were meshed with 0.6 h and 0.4 h (`MESH_MIN_FRAC`); `driver.py` sets these values. The values used are stored in each result file (`h_mm`, `min_size_mm`).

Solver: all results in `results/` were computed with CalculiX except the footbridge CAD solid (241k nodes), which was solved with `pysolve.py`. The solver is stored in each result file; with the default `CCX_MAX_NODES` a new analysis of the footbridge CAD solid uses CalculiX.

## Usage

From `evaluation/`:

```
blender --background --factory-startup --python make_refnd.py -- ../benchmarks/<case> refnd/raw/<case>.stl
python driver.py voxel,refnd,cad results_new 2
python results_table.py results_new
```

The first line is executed once per benchmark. `driver.py` skips jobs whose result file exists, so it needs a new output folder; `results/` keeps the published results. gmsh does not produce identical meshes each time, so a new analysis differs from `results/` in the last digits; repeated analyses of the three cantilever models and the chair reference gave the same volumes and compliances within 0.05 %.

Requirements: the Python packages in `../requirements.txt`, CalculiX 2.22 (path in the environment variable `CCX`) and Blender 5.3 for `make_refnd.py`. The solver output (`*.dat`, `*.inp`) is not versioned.
