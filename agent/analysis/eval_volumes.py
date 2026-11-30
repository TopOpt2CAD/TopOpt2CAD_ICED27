import numpy as np, trimesh, json, time, sys
from pathlib import Path
REPO = str(Path(__file__).resolve().parents[2]) + '/'  # repository root
D = REPO + 'benchmarks/'
E = REPO + 'work/cad_eval/'
CASES = [('01_l_bracket', 'lbracket_cad'), ('02_footbridge', 'footbridge_cad'), ('03_chair', 'chair_cad'), ('04_cantilever', 'cantilever_cad')]
S = int(sys.argv[1]) if len(sys.argv) > 1 else 2
print('embree', trimesh.ray.has_embree)
out = {}
for case, cad in CASES:
    v = np.load(D + case + '/stage0_input/voxels.npz')
    occ, solid, void = v['occupied'], v['solid'], v['void']
    p = float(v['pitch_mm']); o = v['origin_mm']
    rep = json.load(open(D + case + '/stage1_surface/report.json'))
    m_cad = trimesh.load(E + cad + '.stl')
    m_srf = trimesh.load(D + case + '/stage1_surface/surface.stl')
    m_q = trimesh.load(D + case + '/stage3_quad_mesh/quad_volume.obj', process=False)
    m_nd = trimesh.load(D + case + '/stage0_input/non_design.stl')
    # sub-voxel sample points
    n = np.array(occ.shape)
    g = [(np.arange(n[a] * S) + 0.5) * p / S + o[a] for a in range(3)]
    P = np.stack(np.meshgrid(*g, indexing='ij'), -1).reshape(-1, 3)
    idx = np.floor((P - o) / p).astype(int)
    in_vox = occ[idx[:, 0], idx[:, 1], idx[:, 2]]
    t = time.time()
    in_cad = m_cad.contains(P)
    in_srf = m_srf.contains(P)
    in_q = np.zeros(len(P), bool)
    for b in m_q.split(only_watertight=False):
        in_q |= b.contains(P)
    in_nd = m_nd.contains(P)
    in_s3 = in_q | in_nd
    dt = time.time() - t
    iou = lambda a, b: float((a & b).sum() / (a | b).sum())
    r = dict(pitch=p, voxel_vol=float(occ.sum() * p ** 3), solid_in_occ=bool((solid <= occ).all()) if solid.dtype == bool else None,
             solid_vox=int(solid.sum()), void_vox=int(void.sum()),
             surface_vol=float(m_srf.volume), quad_vol=float(m_q.volume), nd_vol=float(m_nd.volume), cad_vol_stl=float(m_cad.volume),
             cad_watertight=bool(m_cad.is_watertight), cad_bbox=m_cad.bounds.round(2).tolist(),
             iou_cad_vox=iou(in_cad, in_vox), iou_cad_srf=iou(in_cad, in_srf), iou_srf_vox=iou(in_srf, in_vox),
             samples=int(len(P)), sample_vol_cad=float(in_cad.sum() * (p / S) ** 3), sample_vol_vox=float(in_vox.sum() * (p / S) ** 3), sample_vol_srf=float(in_srf.sum() * (p / S) ** 3), sample_vol_s3=float(in_s3.sum() * (p / S) ** 3), iou_s3_vox=iou(in_s3, in_vox), n_quad_bodies=len(m_q.split(only_watertight=False)), t=round(dt, 1))
    out[case] = r
    print(case, json.dumps(r))
json.dump(out, open(E + 'volumes_s%d.json' % S, 'w'), indent=1)
