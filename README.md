# CAD reconstruction of topology-optimized geometry using a multimodal LLM

Code, inputs and results of the four benchmarks reported in the ICED27 paper *CAD reconstruction of topology-optimized geometry using a multimodal LLM*.

The workflow follows the skeleton-based reconstruction of Mayer and Wartzack (2023) and assigns its manual retopology step to a multimodal LLM agent (Claude Opus 5.5). The agent builds a quadrilateral skeleton from the medial skeleton in Blender and converts the thickened mesh into a CAD solid in Autodesk Fusion, both through the Model Context Protocol (MCP).

| Stage | Step | Code | Output per benchmark |
|---|---|---|---|
| 0 | Input: voxel model from topology optimization and the non-design regions | – | `stage0_input/` |
| 1 | Surface of the voxel model: marching cubes, isotropic remeshing, 10 iterations of Laplacian smoothing | `medial_skeleton.py` | `stage1_surface/` |
| 2 | Medial axis transform from the inner Voronoi poles (Amenta et al., 2001), 5 smoothing iterations, merging of close vertices | `medial_skeleton.py` | `stage2_mat/` |
| 3 | Agent in Blender: quadrilateral skeleton, radius mapping, two-sided thickening, rim, OBJ export | `agent/blender/`, `agent/transcripts/` | `stage3_quad_mesh/` |
| 4 | Agent in Fusion: T-spline and B-Rep conversion, non-design regions, overlap check, Boolean union, STEP export | `agent/fusion/` | `stage4_cad/` |
| – | Finite-element comparison of voxel model, smoothed reference and CAD solid | `evaluation/` | `evaluation/results/` |

## Repository layout

```
medial_skeleton.py  stages 1 and 2 (no agent)
agent/              the scripts the agent wrote and executed in Blender (stage 3) and Fusion (stage 4), and the transcripts of the four benchmarks, including the prompt
benchmarks/         01_l_bracket, 02_footbridge, 03_chair, 04_cantilever: input (stage0_input/) and the outputs of every stage
evaluation/         FE comparison of voxel model, smoothed reference and CAD solid
```

Each folder has its own README.

## Results

Printed by `python evaluation/results_table.py`:

| Benchmark | Volume CAD | Volume Ref. | Volume Voxel | Compliance CAD | Compliance Ref. | Compliance Voxel |
|---|---|---|---|---|---|---|
| L-bracket | 123,550 cm³ | 121,612 cm³ | 165,250 cm³ | 360.9 J | 437.9 J | 254.1 J |
| Footbridge | 320.1 cm³ | 336.8 cm³ | 370.0 cm³ | 1.763 mJ | 1.224 mJ | 1.186 mJ |
| Chair | 4,692 cm³ | 6,162 cm³ | 6,739 cm³ | 13.04 mJ | 3.942 mJ | 3.826 mJ |
| Cantilever | 32.02 cm³ | 32.44 cm³ | 40.50 cm³ | 0.4378 µJ | 0.3695 µJ | 0.3000 µJ |

Volumes include the non-design regions. Ref. is the smoothed stage-1 surface with the exact non-design regions.

## Reproducing

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python medial_skeleton.py 01_l_bracket
```

Stages 1 and 2 overwrite `benchmarks/<case>/stage1_surface/` and `stage2_mat/`.

Stages 3 and 4 need Blender 5.3 with the Blender MCP add-on, Autodesk Fusion with its MCP server, and an MCP client; `mcp.example.json` shows the server configuration (copy it to `.mcp.json` and set the Blender MCP path). The agent receives the prompt that opens each transcript in `agent/transcripts/`; it is the same for all benchmarks apart from the case path. Because the agent decides the quadrilateral skeleton itself, repeating a benchmark can produce a different skeleton than the one in `stage3_quad_mesh/`.

The FE comparison is described in `evaluation/README.md`.

## References

- Amenta, N., Choi, S., & Kolluri, R. K. (2001). The power crust, unions of balls, and the medial axis transform. *Computational Geometry*, 19(2–3), 127–153.
- Mayer, J., & Wartzack, S. (2023). Computational geometry reconstruction from 3D topology optimization results: A new parametric approach by the medial axis. *Computer-Aided Design and Applications*, 20(5), 960–975.
- Nana, A., Cuillière, J.-C., & François, V. (2017). Automatic reconstruction of beam structures from 3D topology optimization results. *Computers & Structures*, 189, 62–82.
