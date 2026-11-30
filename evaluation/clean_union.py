"""Remesh the Blender union refnd/raw/CASE.stl at FACTOR x the stage-1 surface edge (removes boolean slivers, 30-deg
features kept). usage: python clean_union.py CASE FACTOR OUT"""
import sys
from pathlib import Path
import numpy as np
import pymeshlab, trimesh
c, fac, out = sys.argv[1], float(sys.argv[2]), sys.argv[3]
here = Path(__file__).parent
D = Path(__file__).resolve().parents[1] / "benchmarks" / c
L = float(trimesh.load(D / "stage1_surface/surface.stl").edges_unique_length.mean())
pitch = float(np.load(D / "stage0_input/voxels.npz")["pitch_mm"])
ms = pymeshlab.MeshSet()
ms.load_new_mesh(str(here / "refnd/raw" / f"{c}.stl"))
ms.meshing_remove_duplicate_vertices()
ms.meshing_isotropic_explicit_remeshing(iterations=8, targetlen=pymeshlab.PureValue(fac * L), featuredeg=30,
                                        maxsurfdist=pymeshlab.PureValue(0.02 * pitch))
ms.save_current_mesh(out, binary=True)
r, u = trimesh.load(here / "refnd/raw" / f"{c}.stl"), trimesh.load(out)
print(f"{c} x{fac} faces {len(u.faces)} wt {u.is_watertight} V {u.volume/r.volume-1:+.3%} minAngle {np.degrees(u.face_angles.min()):.2g}")
