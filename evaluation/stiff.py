"""Stiffness comparison: Stage-4 CAD solid vs smoothed stage-1 surface (surface.stl).

Both models: gmsh tets, straight-sided C3D10, same max size and curvature setting from load_cases/CASE.json,
CalculiX 2.22, same E/nu, same support/load regions picked by one geometric rule, same total load.

usage: python stiff.py CASE MODEL LEVEL OUTDIR
  MODEL = voxel (thresholded voxels, exact cube faces, surface_raw.stl) | cad (STEP via OCC, from load_cases/CASE.json) | ref (smoothed surface.stl) | refnd (smoothed surface with the
          exact non-design boxes restored, refnd/CASE.stl) | cadstl (CAD tessellated
          to STL, then the same discrete pipeline as ref; checks that pipeline)
  LEVEL = fine | coarse
"""
import json, math, os, subprocess, sys, time
from pathlib import Path
import numpy as np
import gmsh

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
D = Path(__file__).resolve().parents[1] / "benchmarks"
CCX = os.environ.get("CCX", r"C:/Program Files/FreeCAD 1.1/bin/ccx.exe")  # CalculiX 2.22
STEP = {"01_l_bracket": "lbracket_cad.step", "02_footbridge": "footbridge_cad.step",
        "03_chair": "chair_cad.step", "04_cantilever": "cantilever_cad.step"}
# outward side of each supported and loaded CAD face: signs.json; checked by the CAD analysis (selected area = CAD face area)
RULES = {"tight": (45.0, 0.5), "wide": (60.0, 1.0)}   # (max normal angle deg, max plane distance in voxel pitches)
RULES = {k: v for k, v in RULES.items() if k in os.environ.get("RULES", "tight,wide").split(",")}
CCX_MAX_NODES = int(os.environ.get("CCX_MAX_NODES", "300000"))
FIELD = bool(os.environ.get("FIELD"))                    # 1 = also save the nodal displacement field (npz)
MIN_FRAC = float(os.environ.get("MESH_MIN_FRAC", "0"))  # minimum element size as a fraction of h (discrete surfaces only)
NETGEN = int(os.environ.get("NETGEN", "0"))             # 1 = extra Netgen tet optimisation (removes slivers)

case, model, level, outdir = sys.argv[1], sys.argv[2], sys.argv[3], Path(sys.argv[4])
outdir.mkdir(parents=True, exist_ok=True)
lc = json.loads((Path(__file__).resolve().parent / "load_cases" / f"{case}.json").read_text(encoding="utf-8"))
rep = json.loads((D / case / "stage1_surface/report.json").read_text(encoding="utf-8"))
pitch = float(rep["pitch_mm"][0])
mv = lc["mesh"]
h = mv["fine_max_target_size_mm"] if level == "fine" else mv["coarse_max_target_size_mm"]
curv = mv["curvature_points_per_circle_coarse_fine"][1 if level == "fine" else 0]
h = float(os.environ.get("H_OVERRIDE", h))              # test hook: other max element size
curv = float(os.environ.get("CURV_OVERRIDE", curv))     # L-bracket CAD coarse: gmsh PLC error at 10, meshes at 12
tag = f"{case}_{model}_{level}" + os.environ.get("TAG", "")
log = {"case": case, "model": model, "level": level, "algo2d": int(os.environ.get("ALGO2D", "6")), "h_mm": h, "curvature_pts": curv, "pitch_mm": pitch,
       "min_size_mm": (0.0 if model == "cad" else MIN_FRAC * h), "netgen_opt": NETGEN}
t0 = time.time()


# ---------------------------------------------------------------- mesh
def set_mesh_options():
    gmsh.option.setNumber("General.NumThreads", 16)
    gmsh.option.setNumber("Mesh.MeshSizeMax", h)
    gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", curv)
    # CAD: no minimum size (a minimum makes the surface mesh self-intersect at thin CAD features).
    # STL models: minimum MESH_MIN_FRAC * h (driver.py), otherwise curvature sizing on the everywhere-curved surface gives ~10x the CAD mesh.
    gmsh.option.setNumber("Mesh.MeshSizeMin", 0.0 if model == "cad" else MIN_FRAC * h)
    gmsh.option.setNumber("Mesh.ElementOrder", 2)
    gmsh.option.setNumber("Mesh.SecondOrderLinear", 1)
    gmsh.option.setNumber("Mesh.Optimize", 1)
    gmsh.option.setNumber("Mesh.OptimizeNetgen", NETGEN)
    gmsh.option.setNumber("Mesh.Algorithm", int(os.environ.get("ALGO2D", "6")))   # 6 = gmsh default; retry hook


def discrete_volume_from_stl(stl):
    gmsh.merge(str(stl))
    gmsh.model.mesh.classifySurfaces(40 * math.pi / 180, True, True, math.pi)
    gmsh.model.mesh.createGeometry()
    surfs = gmsh.model.getEntities(2)
    sl = gmsh.model.geo.addSurfaceLoop([s[1] for s in surfs])
    gmsh.model.geo.addVolume([sl])
    gmsh.model.geo.synchronize()


gmsh.initialize()
gmsh.option.setNumber("General.Terminal", 0)
step = D / case / "stage4_cad" / STEP[case]
if model == "cad":
    gmsh.model.occ.importShapes(str(step))
    gmsh.model.occ.synchronize()
    log["geom_volume_mm3"] = sum(gmsh.model.occ.getMass(3, v[1]) for v in gmsh.model.getEntities(3))
elif model == "refnd":
    # smoothed surface UNION exact non-design boxes (non_design.stl; Blender exact boolean, make_refnd.py), then a
    # light isotropic remesh to remove boolean slivers (clean_union.py: stage-1 edge length, 0.8x for the cantilever
    # where gmsh's reparametrisation fails at 1x). Same gmsh pipeline as ref from here on.
    import trimesh
    stl = Path(__file__).parent / "refnd" / f"{case}.stl"
    discrete_volume_from_stl(stl)
    log["geom_volume_mm3"] = float(trimesh.load(Path(__file__).parent / "refnd/raw" / f"{case}.stl").volume)
    log["surface_volume_mm3"] = float(trimesh.load(stl).volume)
elif model == "ref":
    stl = D / case / "stage1_surface/surface.stl"
    discrete_volume_from_stl(stl)
    import trimesh
    log["geom_volume_mm3"] = float(trimesh.load(stl).volume)
elif model == "voxel":
    # thresholded voxel design proposal: exact cube boundary from stage 1 (surface_raw.stl), same gmsh pipeline as ref
    import trimesh
    stl = D / case / "stage1_surface/surface_raw.stl"
    discrete_volume_from_stl(stl)
    log["geom_volume_mm3"] = float(trimesh.load(stl).volume)
elif model == "cadstl":
    gmsh.model.occ.importShapes(str(step))
    gmsh.model.occ.synchronize()
    log["geom_volume_mm3"] = sum(gmsh.model.occ.getMass(3, v[1]) for v in gmsh.model.getEntities(3))
    gmsh.option.setNumber("Mesh.MeshSizeMax", h / 3)
    gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 24)
    gmsh.model.mesh.generate(2)
    stl = outdir / f"{tag}_tess.stl"
    gmsh.write(str(stl))
    gmsh.clear()
    discrete_volume_from_stl(stl)
else:
    raise SystemExit("bad model")
set_mesh_options()
gmsh.model.mesh.generate(3)
ntags, xyz, _ = gmsh.model.mesh.getNodes()
xyz = xyz.reshape(-1, 3)
idx = np.full(int(ntags.max()) + 1, -1, dtype=np.int64)
idx[ntags.astype(np.int64)] = np.arange(len(ntags))
etypes, _, enodes = gmsh.model.mesh.getElements(3)
assert list(etypes) == [11], etypes          # 10-node tets only
tet = idx[np.asarray(enodes[0], dtype=np.int64).reshape(-1, 10)]
gmsh.finalize()
log["mesh_s"] = round(time.time() - t0, 1)

# gmsh -> Abaqus/CalculiX C3D10 node order, derived from midpoints (straight-sided)
pairs = [(0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3)]
perm = [0, 1, 2, 3]
for a, b in pairs:
    mid = 0.5 * (xyz[tet[:, a]] + xyz[tet[:, b]])
    hit = [k for k in range(4, 10) if np.allclose(xyz[tet[:, k]], mid, atol=1e-6 * h)]
    assert len(hit) == 1, (a, b, hit)
    perm.append(hit[0])
tet = tet[:, perm]
used = np.unique(tet)
P = xyz[tet[:, :4]]
vol6 = np.einsum("ij,ij->i", np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), P[:, 3] - P[:, 0])
assert (vol6 > 0).all(), "negative tets"
Lmax = np.max([np.linalg.norm(P[:, a] - P[:, b], axis=1) for a, b in [(0, 1), (1, 2), (0, 2), (0, 3), (1, 3), (2, 3)]], axis=0)
qual = np.sqrt(2) * vol6 / Lmax ** 3                   # 1 = regular tet
log.update(nodes=int(len(used)), elements=int(len(tet)), mesh_volume_mm3=float(vol6.sum() / 6),
           tet_quality_min=float(qual.min()), tets_quality_below_0p01=int((qual < 0.01).sum()))

# boundary faces (6-node triangles) with outward normals
EM = {(0, 1): 4, (1, 2): 5, (0, 2): 6, (0, 3): 7, (1, 3): 8, (2, 3): 9}
FACES = [(0, 1, 2), (0, 3, 1), (1, 3, 2), (2, 3, 0)]
fc = np.concatenate([tet[:, list(f)] for f in FACES])
fm = np.concatenate([tet[:, [EM[tuple(sorted((f[0], f[1])))], EM[tuple(sorted((f[1], f[2])))],
                             EM[tuple(sorted((f[2], f[0])))]]] for f in FACES])
owner = np.tile(np.arange(len(tet)), 4)
key = np.sort(fc, axis=1)
key = (key[:, 0] << 42) | (key[:, 1] << 21) | key[:, 2]
u, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
bnd = cnt[inv] == 1
fc, fm, owner = fc[bnd], fm[bnd], owner[bnd]
A, B, C = xyz[fc[:, 0]], xyz[fc[:, 1]], xyz[fc[:, 2]]
nrm = np.cross(B - A, C - A)
cen = (A + B + C) / 3
tc = xyz[tet[owner, :4]].mean(axis=1)
flip = np.einsum("ij,ij->i", nrm, cen - tc) < 0
nrm[flip] *= -1
area = 0.5 * np.linalg.norm(nrm, axis=1)
nhat = nrm / (2 * area[:, None])
log["boundary_area_mm2"] = float(area.sum())


def plane_of(f):
    bb = np.array(f["bbox_mm"]).reshape(2, 3)
    ax = int(np.argmin(bb[1] - bb[0]))
    return bb, ax, float(bb[:, ax].mean())


def select(f, sign, rule):
    ang, dp = RULES[rule]
    bb, ax, c = plane_of(f)
    ip = [i for i in range(3) if i != ax]
    inb = np.all((cen[:, ip] >= bb[0, ip] - 1e-6) & (cen[:, ip] <= bb[1, ip] + 1e-6), axis=1)
    d = (cen[:, ax] - c) * sign
    return inb & (nhat[:, ax] * sign >= math.cos(math.radians(ang))) & (np.abs(d) <= dp * pitch)


SIGNS = json.loads((Path(__file__).parent / "signs.json").read_text())[case]
faces_fix = lc["fixed_faces"]
loads = lc["loads"]
E, nu = lc["E_MPa"], lc["Poisson_ratio"]

results = {}
for rule in RULES:
    sel_fix = np.zeros(len(fc), bool)
    fix_area = []
    for k, f in enumerate(faces_fix):
        s = select(f, SIGNS["fix"][k], rule)
        fix_area.append(float(area[s].sum()))
        sel_fix |= s
    fixed_nodes = np.unique(np.concatenate([fc[sel_fix].ravel(), fm[sel_fix].ravel()]))
    F = np.zeros((len(xyz), 3))
    load_info = {}
    sel_load = np.zeros(len(fc), bool)
    for name, L in loads.items():
        s = np.zeros(len(fc), bool)
        for k, f in enumerate(L["faces"]):
            s |= select(f, SIGNS[name][k], rule)
        sel_load |= s
        a = area[s]
        assert a.sum() > 0, (name, rule)
        R = np.array(L["resultant_N"], float)
        w = a / a.sum()                                       # same total force, spread by area
        for j in range(3):                                    # 6-node triangle, constant traction: 1/3 per mid node
            np.add.at(F, fm[s][:, j], (w[:, None] * R[None, :]) / 3.0)
        cad_area = sum(f["CAD_area_mm2"] for f in L["faces"])
        load_info[name] = {"area_mm2": float(a.sum()), "CAD_area_mm2": cad_area,
                           "area_pct_of_CAD": 100 * float(a.sum()) / cad_area, "tris": int(s.sum())}
    loaded = np.where(np.abs(F).sum(axis=1) > 0)[0]
    # write CalculiX deck (renumber used nodes 1..n)
    ren = np.zeros(len(xyz), np.int64)
    ren[used] = np.arange(1, len(used) + 1)
    job = outdir / f"{tag}_{rule}"
    with open(job.with_suffix(".inp"), "w") as o:
        o.write(f"*HEADING\n{tag} {rule}. N, mm, MPa.\n*NODE\n")
        o.write("".join(f"{ren[i]},{xyz[i,0]:.9g},{xyz[i,1]:.9g},{xyz[i,2]:.9g}\n" for i in used))
        o.write("*ELEMENT,TYPE=C3D10,ELSET=SOLID\n")
        o.write("".join(f"{e+1}," + ",".join(str(ren[n]) for n in t) + "\n" for e, t in enumerate(tet)))
        for nm, ids in (("FIXED", fixed_nodes), ("LOADED", loaded)):
            o.write(f"*NSET,NSET={nm}\n")
            r = ren[ids]
            o.write("".join(",".join(map(str, r[i:i + 12])) + "\n" for i in range(0, len(r), 12)))
        if FIELD:
            o.write(f"*NSET,NSET=ALLN,GENERATE\n1,{len(used)},1\n")
        o.write(f"*MATERIAL,NAME=ISO\n*ELASTIC\n{E},{nu}\n*SOLID SECTION,ELSET=SOLID,MATERIAL=ISO\n")
        o.write("*BOUNDARY\nFIXED,1,3\n*STEP\n*STATIC\n*CLOAD\n")
        for i in loaded:
            for j in range(3):
                if F[i, j] != 0:
                    o.write(f"{ren[i]},{j+1},{F[i,j]:.12g}\n")
        o.write((f"*NODE PRINT,NSET=ALLN\nU\n" if FIELD else "") + "*NODE PRINT,NSET=LOADED\nU\n*NODE PRINT,NSET=FIXED,TOTALS=ONLY\nRF\n"
                "*EL PRINT,ELSET=SOLID,TOTALS=ONLY\nELSE\n*END STEP\n")
    t1 = time.time()
    key_bc = (fixed_nodes.tobytes(), F.tobytes())
    prev = next((r for r in results.values() if r.get("_key") == key_bc), None)
    if prev is not None:                                      # identical supports and loads: same answer
        results[rule] = dict(prev, same_bc_as=prev["rule"], rule=rule)
        job.with_suffix(".inp").unlink()
        continue
    if len(used) <= CCX_MAX_NODES:                            # CalculiX 2.22 (FreeCAD build): 241k nodes ran, 382k crashed
        env = dict(os.environ, OMP_NUM_THREADS="16", CCX_NPROC_EQUATION_SOLVER="16")
        p = subprocess.run([CCX, job.name], cwd=outdir, env=env, capture_output=True, text=True)
        dat = job.with_suffix(".dat")
        if p.returncode != 0 or not dat.is_file():
            raise SystemExit(f"ccx failed rc={p.returncode} {job}: {p.stdout[-2000:]} {p.stderr[-2000:]}")
        lines = dat.read_text().splitlines()
        U, UA = {}, {}
        mode = None
        energy = reaction = None
        for i, ln in enumerate(lines):
            if "displacements" in ln and "LOADED" in ln:
                mode = "u"; continue
            if "displacements" in ln and "ALLN" in ln:
                mode = "uall"; continue
            if "total force" in ln:
                reaction = [float(v) for v in lines[i + 2].split()]; mode = None; continue
            if "internal energy" in ln:
                energy = float(lines[i + 2].split()[0]); mode = None; continue
            if mode in ("u", "uall"):
                sp = ln.split()
                if len(sp) == 4:
                    (U if mode == "u" else UA)[int(sp[0])] = [float(v) for v in sp[1:]]
        Fu = sum(F[i] @ np.array(U[ren[i]]) for i in loaded)  # N*mm
        res = {"solver": "CalculiX 2.22 (SPOOLES)", "compliance_J": Fu / 1000.0,
               "two_strain_energy_J": 2 * energy / 1000.0, "reaction_N": reaction}
        if FIELD:                                             # displacement field + boundary for figures
            np.savez_compressed(outdir / f"{tag}_{rule}_field.npz", xyz=xyz[used],
                                u=np.array([UA[k] for k in range(1, len(used) + 1)]),
                                tri=ren[fc] - 1, fixed=sel_fix, loaded=sel_load, compliance_J=Fu / 1000.0)
    else:                                                     # same deck, own C3D10 solver (validated vs CalculiX)
        p = subprocess.run([sys.executable, str(Path(__file__).parent / "pysolve.py"), str(job.with_suffix(".inp")), os.environ.get("PY_RTOL", "1e-6")],
                           env=dict(os.environ, AMG_THETA="0.1"), capture_output=True, text=True)
        if p.returncode != 0:
            raise SystemExit(f"pysolve failed {job}: {p.stdout[-2000:]} {p.stderr[-3000:]}")
        r = json.loads(p.stdout)
        res = {"solver": "pysolve C3D10 + AMG-CG", "compliance_J": r["compliance_J"], "two_strain_energy_J": None,
               "reaction_N": r["reaction_N"], "cg_iterations": r["cg_iterations"], "relative_residual": r["relative_residual"]}
    results[rule] = {"rule": rule, "fixed_area_mm2": fix_area, "fixed_CAD_area_mm2": [f["CAD_area_mm2"] for f in faces_fix],
                  "fixed_area_pct_of_CAD": 100 * sum(fix_area) / sum(f["CAD_area_mm2"] for f in faces_fix),
                  "fixed_nodes": int(len(fixed_nodes)), "loads": load_info, "applied_N": F.sum(axis=0).tolist(),
                  **res, "solve_s": round(time.time() - t1, 1), "_key": key_bc}
    # keep disk small: the script regenerates the deck
    for ext in ((".frd", ".sta", ".cvg", ".12d") if os.environ.get("KEEP_INP") else (".frd", ".inp", ".sta", ".cvg", ".12d")):
        try: job.with_suffix(ext).unlink()
        except FileNotFoundError: pass

for r in results.values():
    r.pop("_key", None)
log["results"] = results
log["total_s"] = round(time.time() - t0, 1)
(outdir / f"{tag}.json").write_text(json.dumps(log, indent=1), encoding="utf-8")
print(json.dumps(log, indent=1))
