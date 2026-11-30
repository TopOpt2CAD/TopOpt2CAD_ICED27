"""Stages 1 and 2 (code, no agent): design proposal smoothing and Medial Axis Transform,
after Mayer & Wartzack, CAD&A 20(5), 2023, sec. 3.1-3.2.

Stage 1  surface of the thresholded voxels (`occupied` in benchmarks/<case>/stage0_input/voxels.npz): marching
         cubes (default) or the exact voxel boundary, MeshLab isotropic remeshing, outward
         normals, umbrella smoothing (10 x neighbour average).
         -> benchmarks/<case>/stage1_surface/{surface_raw.stl, surface_mc.stl, surface.stl, samples.npz, report.json}
Stage 2  Voronoi inner poles (Amenta et al. 2001) of the samples, radii = polar ball radii,
         connectivity of the surface triangles, 5 x neighbour average, merge of vertices
         closer than 25 % of the design mean edge length.
         -> benchmarks/<case>/stage2_mat/{skeleton_raw.ply, skeleton.ply, skeleton.obj, mat.npz, report.json}

Usage: python medial_skeleton.py [case ...] [--surface mc|voxel] [--iterations 10]
                                [--target-edge 0.25] [--smooth 5] [--merge 0.25] [--only 1|2]
Without a case, all folders in benchmarks/ that contain stage0_input/voxels.npz are processed (existing outputs are overwritten).
"""
import argparse
import json
from pathlib import Path

import numpy as np
import trimesh
from scipy import sparse
from scipy.spatial import Delaunay, cKDTree
from skimage.measure import marching_cubes

ROOT = Path(__file__).resolve().parent / "benchmarks"


# =============================================================== stage 1: smoothing
def load_case(case_dir):
    d = np.load(case_dir / "stage0_input" / "voxels.npz")
    pitch = np.broadcast_to(np.asarray(d["pitch_mm"], float), (3,)).copy()
    origin = np.asarray(d["origin_mm"], float)
    return d["occupied"].astype(bool), pitch, origin


def extract_voxel_faces(occupied, pitch, origin):
    """Exact cube boundary: every face between an occupied and an empty voxel.

    Where voxels touch only along an edge or at a corner, lattice vertices are
    split so the result is a closed 2-manifold (solid treated as face-connected):
    at a lattice edge with four boundary quads, quads of the same voxel are paired,
    and each lattice corner gets one vertex per fan of quads joined by paired edges.
    """
    occ = np.pad(occupied, 1)
    quads, owners = [], []
    # unit-cube corner offsets for the +/- face of each axis, CCW seen from outside
    for ax in range(3):
        u, v = (ax + 1) % 3, (ax + 2) % 3
        for side in (1, -1):
            nb = np.roll(occ, -side, axis=ax)
            idx = np.argwhere(occ & ~nb)
            if not len(idx):
                continue
            base = idx.copy()
            if side == 1:
                base[:, ax] += 1
            eu, ev = np.zeros(3, int), np.zeros(3, int)
            eu[u], ev[v] = 1, 1
            c = np.stack([base, base + eu, base + eu + ev, base + ev], 1)
            if side == -1:
                c = c[:, ::-1]
            quads.append(c)
            owners.append(np.ravel_multi_index(idx.T, occ.shape))
    quads = np.concatenate(quads)            # (Q,4,3) lattice corners
    owners = np.concatenate(owners)
    Q = len(quads)
    shape = np.array(occ.shape) + 1
    corner_id = np.ravel_multi_index(quads.reshape(-1, 3).T, shape).reshape(Q, 4)

    # quad edges (k -> k+1); pair quads on each lattice edge
    qi = np.repeat(np.arange(Q), 4)
    a = corner_id.ravel()
    b = np.roll(corner_id, -1, axis=1).ravel()
    key = np.minimum(a, b) * shape.prod() + np.maximum(a, b)
    order = np.lexsort((owners[qi], key))
    key_s, q_s = key[order], qi[order]
    starts = np.r_[0, np.flatnonzero(np.diff(key_s)) + 1, len(key_s)]
    counts = np.diff(starts)
    if not np.all((counts == 2) | (counts == 4)):
        raise RuntimeError("unexpected lattice edge valence")
    # sorted by owner inside each group: pairs are (0,1) and (2,3)
    pa, pb = q_s[0::2], q_s[1::2]
    pair_edge = key_s[0::2]

    # union-find of (quad, corner) incidences joined across paired edges
    inc = np.arange(Q * 4).reshape(Q, 4)     # incidence id = quad*4 + local corner
    parent = np.arange(Q * 4)

    def find(x):
        r = x
        while parent[r] != r:
            r = parent[r]
        while parent[x] != r:
            parent[x], x = r, parent[x]
        return r

    lut = {}
    for q in range(Q):
        for k in range(4):
            lut[(q, corner_id[q, k])] = inc[q, k]
    ends_a = pair_edge // shape.prod()
    ends_b = pair_edge % shape.prod()
    for x, y, e0, e1 in zip(pa, pb, ends_a, ends_b):
        for c in (e0, e1):
            r1, r2 = find(lut[(x, c)]), find(lut[(y, c)])
            if r1 != r2:
                parent[r1] = r2
    roots = np.array([find(i) for i in range(Q * 4)])
    _, vid = np.unique(roots, return_inverse=True)
    vid = vid.reshape(Q, 4)
    first = np.zeros(vid.max() + 1, int)
    first[vid.ravel()] = np.arange(Q * 4)
    lattice = quads.reshape(-1, 3)[first]
    verts = (lattice - 1).astype(float)       # padded corner 1 = voxel 0 min corner
    # split copies share a lattice point; pull each slightly into its own voxels so
    # later vertex merging cannot re-join them (offset 1e-3 pitch)
    lat_key = np.ravel_multi_index(lattice.T, shape)
    _, inv, cnt = np.unique(lat_key, return_inverse=True, return_counts=True)
    split = cnt[inv] > 1
    if split.any():
        centres = np.column_stack(np.unravel_index(owners, occ.shape)) - 1 + 0.5
        acc = np.zeros_like(verts)
        n = np.zeros(len(verts))
        np.add.at(acc, vid.ravel(), np.repeat(centres, 4, axis=0))
        np.add.at(n, vid.ravel(), 1)
        direction = acc / n[:, None] - verts
        direction /= np.linalg.norm(direction, axis=1, keepdims=True)
        verts[split] += 1e-3 * direction[split]
    verts = origin + verts * pitch
    faces = np.concatenate([vid[:, [0, 1, 2]], vid[:, [0, 2, 3]]])
    mesh = trimesh.Trimesh(verts, faces, process=False)
    if mesh.volume < 0:
        mesh.invert()
    return mesh


def extract_surface(occupied, pitch, origin):
    padded = np.pad(occupied, 1).astype(np.float32)
    verts, faces, _, _ = marching_cubes(padded, level=0.5, spacing=tuple(pitch),
                                        method="lewiner", allow_degenerate=False)
    # padded index 1 is voxel 0, whose centre is origin + 0.5 * pitch
    verts = verts - pitch + origin + 0.5 * pitch
    mesh = trimesh.Trimesh(verts, faces, process=True)
    mesh.merge_vertices()
    mesh.update_faces(mesh.nondegenerate_faces())
    mesh.remove_unreferenced_vertices()
    if mesh.volume < 0:
        mesh.invert()
    return mesh


def mean_edge(mesh):
    return float(mesh.edges_unique_length.mean())


def refine(mesh, target, iterations=10):
    """Isotropic explicit remeshing (split/collapse/flip/relax/reproject), MeshLab."""
    import pymeshlab
    ms = pymeshlab.MeshSet()
    ms.add_mesh(pymeshlab.Mesh(np.asarray(mesh.vertices, float), np.asarray(mesh.faces, np.int32)))
    ms.meshing_isotropic_explicit_remeshing(iterations=iterations,
                                            targetlen=pymeshlab.PureValue(float(target)),
                                            featuredeg=30.0, checksurfdist=True,
                                            maxsurfdist=pymeshlab.PureValue(float(target)))
    m = ms.current_mesh()
    out = trimesh.Trimesh(m.vertex_matrix(), m.face_matrix(), process=True)
    out.merge_vertices()
    out.update_faces(out.nondegenerate_faces())
    out.remove_unreferenced_vertices()
    if out.volume < 0:
        out.invert()
    return out, iterations


def triangle_quality(mesh):
    """4*sqrt(3)*area / sum of squared edges: 1 = equilateral, 0 = degenerate."""
    t = mesh.triangles
    a = np.linalg.norm(t[:, 1] - t[:, 0], axis=1)
    b = np.linalg.norm(t[:, 2] - t[:, 1], axis=1)
    c = np.linalg.norm(t[:, 0] - t[:, 2], axis=1)
    area = mesh.area_faces
    q = 4 * np.sqrt(3) * area / (a * a + b * b + c * c)
    return {"mean": float(q.mean()), "p05": float(np.percentile(q, 5)), "min": float(q.min())}


def umbrella_smooth(mesh, iterations):
    """Mayer & Wartzack (2023): each vertex is replaced by the average of its neighbours' positions."""
    e = mesh.edges_unique
    n = len(mesh.vertices)
    adj = sparse.coo_matrix((np.ones(2 * len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])),
                            shape=(n, n)).tocsr()
    avg = sparse.diags(1.0 / np.maximum(np.asarray(adj.sum(1)).ravel(), 1)) @ adj
    pts = np.asarray(mesh.vertices, float)
    for _ in range(iterations):
        pts = avg @ pts
    out = mesh.copy()
    out.vertices = pts
    return out


def surface_report(mesh, label):
    return {"label": label, "vertices": int(len(mesh.vertices)), "faces": int(len(mesh.faces)),
            "watertight": bool(mesh.is_watertight), "winding_consistent": bool(mesh.is_winding_consistent),
            "volume_mm3": float(mesh.volume), "area_mm2": float(mesh.area),
            "mean_edge_mm": mean_edge(mesh), "edge_cv": float(mesh.edges_unique_length.std() / mean_edge(mesh)),
            "triangle_quality": triangle_quality(mesh), "min_edge_mm": float(mesh.edges_unique_length.min()),
            "max_edge_mm": float(mesh.edges_unique_length.max()),
            "components": int(len(mesh.split(only_watertight=False))),
            "euler": int(mesh.euler_number), "bounds_mm": mesh.bounds.tolist()}


def prepare_surface(case_dir, iterations=10, target_frac=0.25, surface="mc"):
    occupied, pitch, origin = load_case(case_dir)
    voxel_raw = extract_voxel_faces(occupied, pitch, origin)
    raw = voxel_raw if surface == "voxel" else extract_surface(occupied, pitch, origin)
    refined, steps = refine(raw, target_frac * float(pitch.min()))
    smooth = umbrella_smooth(refined, iterations)

    voxel_volume = float(occupied.sum() * np.prod(pitch))
    rep = {"case": case_dir.name, "source": "voxels.npz:occupied", "pitch_mm": pitch.tolist(),
           "occupied_voxels": int(occupied.sum()), "voxel_volume_mm3": voxel_volume,
           "steps": {"surface": ("exact voxel boundary faces, non-manifold contacts split "
                                 "(solid face-connected)") if surface == "voxel"
                                else "marching cubes on binary occupied, level 0.5",
                     "refinement": f"MeshLab isotropic explicit remeshing, {steps} iterations, target edge "
                                   f"{target_frac} x pitch, feature angle 30 deg, surface distance check",
                     "smoothing": f"umbrella (neighbour average, lambda=1), {iterations} iterations"},
           "voxel_raw": surface_report(voxel_raw, "exact voxel faces (surface_raw.stl)"),
           "raw": surface_report(raw, "pipeline base surface"), "refined": surface_report(refined, "refined"),
           "smoothed": surface_report(smooth, "smoothed (MAT input)")}
    rep["volume_change_smoothing"] = rep["smoothed"]["volume_mm3"] / rep["refined"]["volume_mm3"] - 1
    rep["volume_change_vs_voxels"] = rep["smoothed"]["volume_mm3"] / voxel_volume - 1
    rep["topology_preserved"] = (rep["smoothed"]["euler"] == rep["refined"]["euler"]
                                 and rep["smoothed"]["components"] == rep["refined"]["components"])
    rep["self_intersections_checked"] = False

    out = case_dir / "stage1_surface"
    out.mkdir(exist_ok=True)
    voxel_raw.export(out / "surface_raw.stl")
    if surface != "voxel":
        raw.export(out / "surface_mc.stl")
    smooth.export(out / "surface.stl")
    np.savez_compressed(out / "samples.npz", points=smooth.vertices, normals=smooth.vertex_normals,
                        faces=smooth.faces, mean_edge_length=mean_edge(smooth),
                        design_mean_edge_length=mean_edge(refined))
    (out / "report.json").write_text(json.dumps(rep, indent=2))
    return rep


# =============================================================== stage 2: MAT
def circumcentres(P, T):
    a, b, c, d = (P[T[:, i]] for i in range(4))
    ba, ca, da = b - a, c - a, d - a
    nb, nc, nd = (ba * ba).sum(1), (ca * ca).sum(1), (da * da).sum(1)
    cross_cd, cross_db, cross_bc = np.cross(ca, da), np.cross(da, ba), np.cross(ba, ca)
    den = 2.0 * (ba * cross_cd).sum(1)
    ok = np.abs(den) > 1e-12 * (np.sqrt(nb) * np.sqrt(nc) * np.sqrt(nd) + 1e-300)
    num = nb[:, None] * cross_cd + nc[:, None] * cross_db + nd[:, None] * cross_bc
    cc = np.full_like(a, np.nan)
    cc[ok] = a[ok] + num[ok] / den[ok, None]
    return cc, ok


def grouped_argmax(group, value, n):
    """Index (into the arrays) of the max value per group; -1 where the group is empty."""
    order = np.lexsort((-value, group))
    g = group[order]
    first = np.r_[True, g[1:] != g[:-1]]
    out = np.full(n, -1)
    out[g[first]] = order[first]
    return out


def poles(points, normals):
    n = len(points)
    lo, hi = points.min(0), points.max(0)
    centre, span = (lo + hi) / 2, (hi - lo).max()
    box = centre + 5 * span * np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])
    P = np.vstack([points, box])
    dt = Delaunay(P, qhull_options="Qbb Qc Qz Q12")
    T = dt.simplices
    cc, ok = circumcentres(P, T)

    # (sample, tetra) incidence: Voronoi vertices of each sample's cell
    s = T.ravel()
    t = np.repeat(np.arange(len(T)), 4)
    keep = (s < n) & ok[t]
    s, t = s[keep], t[keep]
    vec = cc[t] - points[s]
    dist = np.linalg.norm(vec, axis=1)

    i1 = grouped_argmax(s, dist, n)
    p1_t = t[i1]
    opp = (vec * (cc[p1_t][s] - points[s])).sum(1) < 0
    i2 = grouped_argmax(s[opp], dist[opp], n)
    has2 = i2 >= 0
    p2_t = np.where(has2, t[opp][np.maximum(i2, 0)], -1)

    # inner pole by normal side
    d1 = ((cc[p1_t] - points) * normals).sum(1)
    d2 = np.where(has2, ((cc[np.maximum(p2_t, 0)] - points) * normals).sum(1), np.inf)
    inner_t = np.where(d1 < 0, p1_t, np.where(d2 < 0, p2_t, -1))
    # fallback: farthest Voronoi vertex on the inner side of the normal
    miss = inner_t < 0
    fallback = 0
    if miss.any():
        side = (vec * normals[s]).sum(1) < 0
        i3 = grouped_argmax(s[side], dist[side], n)
        fill = miss & (i3 >= 0)
        inner_t[fill] = t[side][i3[fill]]
        fallback = int(fill.sum())
    stats = {"samples": n, "tetrahedra": int(len(T)), "degenerate_tetrahedra": int((~ok).sum()),
             "second_pole_found": int(has2.sum()), "p1_inner": int((d1 < 0).sum()),
             "inner_by_fallback": fallback, "no_inner_pole": int((inner_t < 0).sum())}
    return cc, inner_t, stats


def neighbour_average(V, F, iterations):
    if iterations == 0 or len(F) == 0:
        return V
    e = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    e = np.unique(np.sort(e, 1), axis=0)
    n = len(V)
    A = sparse.coo_matrix((np.ones(2 * len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])),
                          shape=(n, n)).tocsr()
    deg = np.asarray(A.sum(1)).ravel()
    M = sparse.diags(1.0 / np.maximum(deg, 1)) @ A
    iso = deg == 0
    for _ in range(iterations):
        nV = M @ V
        nV[iso] = V[iso]
        V = nV
    return V


def clean_faces(F):
    F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]
    _, idx = np.unique(np.sort(F, 1), axis=0, return_index=True)
    return F[np.sort(idx)]


def compact(V, R, F):
    used = np.unique(F)
    remap = -np.ones(len(V), int)
    remap[used] = np.arange(len(used))
    return V[used], R[used], remap[F]


def merge_close(V, R, F, radius):
    """Greedy clustering: each unassigned vertex absorbs unassigned neighbours within radius."""
    tree = cKDTree(V)
    label = -np.ones(len(V), int)
    k = 0
    for i in range(len(V)):
        if label[i] >= 0:
            continue
        nb = np.asarray(tree.query_ball_point(V[i], radius), int)
        nb = nb[label[nb] < 0]
        label[nb] = k
        label[i] = k
        k += 1
    cnt = np.bincount(label, minlength=k)
    NV = np.zeros((k, 3))
    np.add.at(NV, label, V)
    NR = np.bincount(label, weights=R, minlength=k) / cnt
    return NV / cnt[:, None], NR, clean_faces(label[F]), int(len(V) - k)


def skeleton_stats(V, F, R, surface):
    e = np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), 1)
    _, cnt = np.unique(e, axis=0, return_counts=True)
    inside = surface.contains(V) if len(V) else np.array([], bool)
    m = trimesh.Trimesh(V, F, process=False)
    ue = np.unique(e, axis=0)
    G = sparse.coo_matrix((np.ones(len(ue)), (ue[:, 0], ue[:, 1])), shape=(len(V), len(V)))
    ncomp, lab = sparse.csgraph.connected_components(G, directed=False)
    sizes = np.bincount(lab)
    return {"vertices": int(len(V)), "faces": int(len(F)), "edges": int(len(cnt)),
            "boundary_edges": int((cnt == 1).sum()), "manifold_edges": int((cnt == 2).sum()),
            "non_manifold_edges": int((cnt > 2).sum()),
            "components": int(ncomp), "largest_component_vertex_share": float(sizes.max() / len(V)),
            "components_over_10_vertices": int((sizes > 10).sum()),
            "vertices_inside_surface": float(inside.mean()) if len(V) else None,
            "area_mm2": float(m.area),
            "radius_mm": {"min": float(R.min()), "p05": float(np.percentile(R, 5)),
                          "mean": float(R.mean()), "p95": float(np.percentile(R, 95)),
                          "max": float(R.max())}}


def union_of_balls_check(V, R, surface, spacing):
    """Volume fraction of the surface's interior covered by the medial balls (grid sample)."""
    lo, hi = surface.bounds
    axes = [np.arange(lo[i] + spacing / 2, hi[i], spacing) for i in range(3)]
    G = np.stack(np.meshgrid(*axes, indexing="ij"), -1).reshape(-1, 3)
    if len(G) > 400_000:
        G = G[np.random.default_rng(0).choice(len(G), 400_000, replace=False)]
    inside = surface.contains(G)
    tree = cKDTree(V)
    covered = np.zeros(len(G), bool)
    for lo_i in range(0, len(G), 50_000):
        g = G[lo_i:lo_i + 50_000]
        lists = tree.query_ball_point(g, R.max())
        for j, nb in enumerate(lists):
            if nb:
                nb = np.asarray(nb)
                covered[lo_i + j] = np.any(np.linalg.norm(V[nb] - g[j], axis=1) < R[nb])
    return {"grid_spacing_mm": spacing, "interior_points": int(inside.sum()),
            "interior_covered": float(covered[inside].mean()),
            "exterior_points_covered_fraction": float(covered[~inside].mean()),
            "union_over_surface_volume": float(covered.sum() / max(inside.sum(), 1))}


def export_ply(path, V, F, R):
    m = trimesh.Trimesh(V, F, process=False)
    m.vertex_attributes["radius"] = R.astype(np.float32)
    path.write_bytes(trimesh.exchange.ply.export_ply(m, encoding="binary", vertex_normal=False,
                                                     include_attributes=True))


def medial_axis(case_dir, smooth_iter=5, merge_frac=0.25):
    d = np.load(case_dir / "stage1_surface" / "samples.npz")
    points, normals, faces = d["points"], d["normals"], d["faces"]
    design_edge = float(d["design_mean_edge_length"])
    surface = trimesh.Trimesh(points, faces, process=False)

    cc, inner_t, pole_stats = poles(points, normals)
    if (inner_t < 0).any():
        raise RuntimeError(f"{pole_stats['no_inner_pole']} samples without an inner pole")
    # skeleton vertices = distinct Voronoi vertices used as inner poles
    uniq, vid = np.unique(inner_t, return_inverse=True)
    V0 = cc[uniq]
    R_sample = np.linalg.norm(cc[inner_t] - points, axis=1)
    R0 = np.zeros(len(uniq))
    np.maximum.at(R0, vid, R_sample)  # identical up to round-off (all samples on the ball)
    F0 = clean_faces(vid[faces])
    V0, R0, F0 = compact(V0, R0, F0)
    raw_stats = skeleton_stats(V0, F0, R0, surface)

    V1 = neighbour_average(V0, F0, smooth_iter)
    V2, R2, F2, merged = merge_close(V1, R0, F0, merge_frac * design_edge)
    V2, R2, F2 = compact(V2, R2, F2)
    final_stats = skeleton_stats(V2, F2, R2, surface)

    pitch = float(np.mean(surface.edges_unique_length)) * 2
    rep = {"case": case_dir.name, "poles": pole_stats,
           "steps": {"voronoi": "scipy Delaunay (Qhull) dual, +8 bounding-box points",
                     "poles": "Amenta-Bern: farthest Voronoi vertex, then farthest on opposite side",
                     "inner_outer": "surface normal side",
                     "connectivity": "surface triangles mapped to inner poles",
                     "smoothing": f"neighbour average, {smooth_iter} iterations",
                     "merge": f"greedy, radius {merge_frac} x design mean edge = {merge_frac * design_edge:.4f} mm"},
           "skeleton_raw": raw_stats, "merged_vertices": merged, "skeleton": final_stats,
           "union_of_balls_raw": union_of_balls_check(V0, R0, surface, pitch)}
    out = case_dir / "stage2_mat"
    out.mkdir(exist_ok=True)
    export_ply(out / "skeleton_raw.ply", V0, F0, R0)
    export_ply(out / "skeleton.ply", V2, F2, R2)
    trimesh.Trimesh(V2, F2, process=False).export(out / "skeleton.obj")
    np.savez_compressed(out / "mat.npz", vertices=V2, faces=F2, radii=R2,
                        raw_vertices=V0, raw_faces=F0, raw_radii=R0,
                        sample_pole=vid, sample_radius=R_sample)
    (out / "report.json").write_text(json.dumps(rep, indent=2))
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cases", nargs="*")
    ap.add_argument("--surface", choices=["voxel", "mc"], default="mc")
    ap.add_argument("--iterations", type=int, default=10)
    ap.add_argument("--target-edge", type=float, default=0.25)
    ap.add_argument("--smooth", type=int, default=5)
    ap.add_argument("--merge", type=float, default=0.25)
    ap.add_argument("--only", choices=["1", "2"])
    a = ap.parse_args()
    dirs = [ROOT / c for c in a.cases] if a.cases else sorted(p for p in ROOT.iterdir() if (p / "stage0_input" / "voxels.npz").exists())
    for d in dirs:
        if a.only != "2":
            r = prepare_surface(d, a.iterations, a.target_edge, a.surface)
            s = r["smoothed"]
            print(f"{r['case']:14s} stage 1: V {s['vertices']:7d}  edge {s['mean_edge_mm']:.3f} mm  "
                  f"watertight {s['watertight']}  comps {s['components']}  euler {s['euler']}  "
                  f"dV smooth {r['volume_change_smoothing']:+.1%}  dV vs voxels {r['volume_change_vs_voxels']:+.1%}")
        if a.only != "1":
            r = medial_axis(d, a.smooth, a.merge)
            s, u = r["skeleton"], r["union_of_balls_raw"]
            print(f"{r['case']:14s} stage 2: raw V {r['skeleton_raw']['vertices']:6d} -> V {s['vertices']:6d} "
                  f"F {s['faces']:6d}  nonmanifold {s['non_manifold_edges']:5d}  inside {s['vertices_inside_surface']:.3f}  "
                  f"r {s['radius_mm']['min']:.2f}-{s['radius_mm']['max']:.2f} mm  "
                  f"balls cover {u['interior_covered']:.3f} (outside {u['exterior_points_covered_fraction']:.3f})")


if __name__ == "__main__":
    main()
