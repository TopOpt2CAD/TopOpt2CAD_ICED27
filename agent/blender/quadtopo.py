# Stage 3 helpers, exec'd inside the open Blender session (scratchpad only).
import bpy, bmesh, math
import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree
from mathutils.bvhtree import BVHTree

Y0 = 1000.0  # mirror plane y = Y0/2


def unit(v):
    v = np.asarray(v, float)
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def ma_arrays():
    me = bpy.data.objects['MA_skeleton'].data
    n = len(me.vertices)
    co = np.empty(n * 3, np.float32)
    me.vertices.foreach_get('co', co)
    r = np.empty(n, np.float32)
    me.attributes['radius'].data.foreach_get('value', r)
    return co.reshape(-1, 3).astype(float), r.astype(float)


def refine_point(MV, p, t=None, rad=None, slab=None, it=4):
    rad = REF_RAD if rad is None else rad
    slab = REF_SLAB if slab is None else slab
    p = np.array(p, float)
    for _ in range(it):
        rel = MV - p
        if t is None:
            m = np.einsum('ij,ij->i', rel, rel) < rad * rad
            if m.sum() < 5:
                break
            p = MV[m].mean(0)
        else:
            s = rel @ t
            perp = rel - np.outer(s, t)
            m = (np.abs(s) < slab) & (np.einsum('ij,ij->i', perp, perp) < rad * rad)
            if m.sum() < 5:
                break
            q = MV[m].mean(0) - p
            p = p + q - t * (q @ t)
    return p


def dense_polyline(MV, A, B, step=None, rad=None, refine_end=False):
    step = STEP if step is None else step
    rad = REF_RAD if rad is None else rad
    A = np.array(A, float); B = np.array(B, float)
    L = np.linalg.norm(B - A)
    n = max(3, int(round(L / step)))
    pts = np.array([A + (B - A) * k / n for k in range(n + 1)])
    for _pass in range(2):
        new = pts.copy()
        for k in range(1, n):
            t = unit(pts[min(k + 1, n)] - pts[max(k - 1, 0)])
            new[k] = refine_point(MV, pts[k], t, rad=rad)
        for _ in range(3):
            new[1:-1] = 0.25 * new[:-2] + 0.5 * new[1:-1] + 0.25 * new[2:]
        pts = new
    return pts


def arclen(P):
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])


def at_len(P, S, s):
    s = float(np.clip(s, 0, S[-1]))
    k = int(np.searchsorted(S, s, side='right') - 1)
    k = min(max(k, 0), len(S) - 2)
    f = (s - S[k]) / max(S[k + 1] - S[k], 1e-9)
    p = P[k] * (1 - f) + P[k + 1] * f
    t = unit(P[k + 1] - P[k])
    return p, t


MAXIS = 1   # axis of the mirror plane (coordinate MAXIS = Y0/2) [own]


def mirror_p(p):
    p = np.array(p, float).copy(); p[..., MAXIS] = Y0 - p[..., MAXIS]; return p


def mirror_n(n):
    n = np.array(n, float).copy(); n[..., MAXIS] = -n[..., MAXIS]; return n


def poly_via(MV, A, B, vias):
    """dense_polyline through fixed waypoints [own]"""
    pts = [np.array(A, float)] + [np.array(v, float) for v in vias] + [np.array(B, float)]
    segs = [dense_polyline(MV, pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    return np.vstack([segs[0]] + [s[1:] for s in segs[1:]])


# ---------------------------------------------------------------- topology (manual interpretation)
FRONT_NODES = {  # first guesses, refined on the MA
    'L': (79, 38, 679), 'BL': (688, 38, 88), 'B13': (888, 88, 25), 'BR': (1371, 38, 96),
    'C': (975, 258, 979), 'R': (1912, 162, 712)}
SHARED_NODES = {'W': (962, 500, 1596)}
NODE_NORMAL = {'B13': (0, 0, 1), 'W': (1, 0, 0)}   # others: plane fit of arm directions (ref +y)
FREE_ENDS = {'col': (28, 150, 1972), 'ev': (1955, 210, 1010), 'wt': (975, 500, 1970)}
# name: (node a, node b or None, half width h [mm], sheet-normal hint or None[, half width at the node plane])
FRONT_MEMBERS = {
    'col': ('L', None, 27, (1, 0, 0), 12),
    'bld': ('L', 'BL', 18, (0, 1, 0)),
    'bc1': ('BL', 'B13', 18, (0, 0, 1), 12),
    'bc2': ('B13', 'BR', 18, (0, 0, 1), 12),
    'rd':  ('BR', 'R', 15, None),
    'ev':  ('R', None, 18, None),
    'al':  ('C', 'BL', 15, None),
    'ar':  ('C', 'BR', 15, None),
    'tl':  ('C', 'L', 15, None),
    'tr':  ('C', 'R', 15, None),
    'wl':  ('C', 'W', 47, (1, 0, 0), 15),
}
SHARED_MEMBERS = {
    'tie': ('B13', 'B13_b', 8, (0, 0, 1)),
    'wt':  ('W', None, 115, (1, 0, 0)),
}
ARM_S = 170.0    # arm direction measured this far from the node [own]
SEG = 170.0      # target quad length along members [own]
RAMP = 200.0     # length over which a member twists from node plane to its own sheet plane [own]
MARGIN = 4.0     # extra gap kept between neighbouring arms near a node [own]
R_GAP = 28.0     # radius assumed for the gap rule between neighbouring arms [own]
FIXED_NODES = {'L': (40, 35, 690)}  # placed by hand on the MA corner [own]
# scale parameters (defaults = L-bracket, mm)
REF_RAD = 80.0; REF_SLAB = 30.0; STEP = 30.0; NODE_RAD = 70.0; RAD_EST = 80.0
PAD_MIN = 25.0; MIN_SPAN = 20.0; SM_MIN = 20.0
END_W = {}        # free-end member -> forced width direction of its end edge [own]
STRIPS = []       # separate free strips: dict(name, P0, P1, n, h, nseg) [own]
REFINE_ZMIN = None  # MA vertices below this z are ignored when placing quads [own]
REFINE_KEEP = None  # optional callable MV -> bool mask of MA vertices used when placing quads [own]
PATHS = []          # separate 2-lane ribbons along a polyline: dict(name, P (N,3), W (3,) or n (3,), h (N,)) [own]
VIA = {}            # member -> waypoints of its centre line [own]
FLARE = {}          # free-end member -> (half width at the free end, ramp length) [own]
NPROF = {}          # member -> [(z, sheet normal), ...] normal profile over z, blended from the node normal [own]
HPROF = {}          # member -> [(z, half width), ...] half width profile over z [own]
ZSTATIONS = {}      # free-end member -> z levels of its stations (centre line rising in z); end station added [own]
XMIRROR = None      # x of a second mirror plane (x-symmetric cases) [own]
XPAIR_NODES = {}; XPAIR_MEMBERS = {}; XSYM_MEMBERS = []
GAP_H = max      # half width used in the gap rule (L-bracket: max of both arms) [own]


def build_graph(MV, MR):
    nodes = {}
    for k, p in FRONT_NODES.items():
        P = np.array(FIXED_NODES[k], float) if k in FIXED_NODES else refine_point(MV, p, None, rad=NODE_RAD)
        nodes[k] = {'P': P}
        nodes[k + '_b'] = {'P': mirror_p(P)}
    for k, p in SHARED_NODES.items():
        P = refine_point(MV, p, None, rad=NODE_RAD); P[MAXIS] = Y0 / 2
        nodes[k] = {'P': P}
    def mx(q):
        q = np.array(q, float).copy(); q[..., 0] = XMIRROR - q[..., 0]; return q
    for k, src in XPAIR_NODES.items():
        nodes[k]['P'] = mx(nodes[src]['P']); nodes[k + '_b']['P'] = mirror_p(nodes[k]['P'])
    members = {}
    for k, spec in FRONT_MEMBERS.items():
        a, b, h, hint = spec[:4]
        hn = spec[4] if len(spec) > 4 else h
        A = nodes[a]['P']; B = nodes[b]['P'] if b else np.array(FREE_ENDS[k], float)
        pl = poly_via(MV, A, B, VIA.get(k, []))
        members[k] = dict(a=a, b=b, h=h, hn=hn, hint=hint, pl=pl)
        ab = (a + '_b') if a in FRONT_NODES else a
        bb = None if b is None else ((b + '_b') if b in FRONT_NODES else b)
        members[k + '_b'] = dict(a=ab, b=bb, h=h, hn=hn, hint=(None if hint is None else tuple(mirror_n(hint))),
                                 pl=np.array([mirror_p(q) for q in pl]))
    for k, spec in SHARED_MEMBERS.items():
        a, b, h, hint = spec[:4]
        hn = spec[4] if len(spec) > 4 else h
        A = nodes[a]['P']; B = nodes[b]['P'] if b else np.array(FREE_ENDS[k], float)
        pl = dense_polyline(MV, A, B)
        if b is not None and b == a + '_b':      # crosses the mirror plane: symmetrise
            n = len(pl)
            pl = np.array([0.5 * (pl[i] + mirror_p(pl[n - 1 - i])) for i in range(n)])
        elif b is None:                         # lies in the mirror plane
            pl[:, MAXIS] = Y0 / 2
        members[k] = dict(a=a, b=b, h=h, hn=hn, hint=hint, pl=pl)
    for k, src in XPAIR_MEMBERS.items():
        members[k]['pl'] = mx(members[src]['pl'])
        members[k + '_b']['pl'] = np.array([mirror_p(q) for q in members[k]['pl']])
    for k in XSYM_MEMBERS:
        pl = members[k]['pl']
        pl = 0.5 * (pl + mx(pl[::-1]))
        members[k]['pl'] = pl
        members[k + '_b']['pl'] = np.array([mirror_p(q) for q in pl])
    for m in members.values():
        m['S'] = arclen(m['pl'])
    # arms per node
    for nk, nd in nodes.items():
        nd['arms'] = []
    for mk, m in members.items():
        for end in ('a', 'b'):
            nk = m[end]
            if nk is None:
                continue
            P = nodes[nk]['P']
            s = ARM_S
            if end == 'a':
                q, _ = at_len(m['pl'], m['S'], s)
            else:
                q, _ = at_len(m['pl'], m['S'], m['S'][-1] - s)
            nodes[nk]['arms'].append({'mk': mk, 'end': end, 'd3': unit(q - P), 'h': m['hn']})
    # node normals
    for nk, nd in nodes.items():
        base = nk[:-2] if nk.endswith('_b') else nk
        if base in NODE_NORMAL:
            n = np.array(NODE_NORMAL[base], float)
            if nk.endswith('_b'):
                n = mirror_n(n)
        else:
            D = np.array([a['d3'] for a in nd['arms']])
            n = np.linalg.svd(D)[2][-1]
            ref = np.zeros(3); ref[MAXIS] = -1.0 if nk.endswith('_b') else 1.0
            if n @ ref < 0:
                n = -n
        nd['n'] = unit(n)
        rel = MV - nd['P']
        mm = np.einsum('ij,ij->i', rel, rel) < RAD_EST ** 2
        nd['r_est'] = float(MR[mm].mean()) if mm.any() else float(MR.mean())
    return nodes, members


def node_patch(nd):
    P, n = nd['P'], nd['n']
    e1 = unit(np.cross(n, [0.3, 0.5, 0.8]))
    e2 = np.cross(n, e1)
    arms = nd['arms']
    for a in arms:
        d = a['d3'] - n * (a['d3'] @ n)
        a['d'] = unit(d)
        a['ang'] = math.atan2(a['d'] @ e2, a['d'] @ e1)
        a['perp'] = np.cross(n, a['d'])
    arms.sort(key=lambda a: a['ang'])
    k = len(arms)
    corners = []
    for i in range(k):
        A, B = arms[i], arms[(i + 1) % k]
        th = (B['ang'] - A['ang']) % (2 * math.pi)
        if k == 1:
            th = 2 * math.pi
        bis = unit(math.cos(th / 2) * A['d'] + math.sin(th / 2) * A['perp'])
        hmax = max(A['h'], B['h'])
        if th < math.radians(170):
            # intersection of A's left offset line and B's right offset line (2D in node plane)
            p1 = A['perp'] * A['h']; d1 = A['d']
            p2 = -B['perp'] * B['h']; d2 = B['d']
            M = np.array([[d1 @ e1, -(d2 @ e1)], [d1 @ e2, -(d2 @ e2)]])
            rhs = np.array([(p2 - p1) @ e1, (p2 - p1) @ e2])
            st = np.linalg.solve(M, rhs)
            X = p1 + d1 * st[0]
            DX = np.linalg.norm(X)
            dirX = X / DX
            Dmin = (R_GAP + GAP_H(A['h'], B['h']) + MARGIN) / math.sin(th / 2) if th < math.radians(120) else 0.0
            g = P + dirX * max(DX, Dmin)
        else:
            D = min(hmax / max(math.sin(th / 2), 0.5), 2 * hmax)
            g = P + bis * D
        corners.append({'g': g, 'th': th, 'bis': bis})
    # arm end edges: corners[i-1] (right of arm i) and corners[i] (left of arm i)
    for i, a in enumerate(arms):
        gl = corners[i]['g']; gr = corners[i - 1]['g']
        pl_ = (gl - P) @ a['d']; pr_ = (gr - P) @ a['d']
        a['s_m'] = max(0.5 * (pl_ + pr_), 0.6 * a['h'], SM_MIN)
        a['mp'] = P + a['d'] * a['s_m']
        a['ext'] = max(pl_, pr_, a['s_m'])
        a['gl'], a['gr'] = i, (i - 1) % k
    # node centre, shifted away from a straight/reflex gap
    c = P.copy()
    big = max(range(k), key=lambda i: corners[i]['th'])
    if corners[big]['th'] >= math.radians(170):
        c = P - corners[big]['bis'] * 0.4 * min(a['s_m'] for a in arms)
    nd['c'] = c
    nd['corners'] = corners


def normal_at(m, nodes, s, L, n_hint):
    na = nodes[m['a']]['n']
    nb = nodes[m['b']]['n'] if m['b'] else None
    if n_hint is not None:
        h = unit(n_hint)
        if h @ na < 0:
            h = -h
        da = s
        db = (L - s) if nb is not None else 1e9
        if nb is not None and (h @ nb) < 0:
            nb = -nb
        wa = min(1.0, da / RAMP); wb = min(1.0, db / RAMP)
        w = min(wa, wb)
        near = na if da <= db else nb
        return unit((1 - w) * near + w * h)
    if nb is None:
        return na
    if nb @ na < 0:
        nb = -nb
    f = s / L
    return unit((1 - f) * na + f * nb)


def build_sheet(name='Quad_skeleton'):
    MV, MR = ma_arrays()
    if REFINE_ZMIN is not None:
        keep = MV[:, 2] >= REFINE_ZMIN
        MV, MR = MV[keep], MR[keep]
    if REFINE_KEEP is not None:
        keep = REFINE_KEEP(MV)
        MV, MR = MV[keep], MR[keep]
    nodes, members = build_graph(MV, MR)
    for nd in nodes.values():
        node_patch(nd)
    verts = []; faces = []
    def addv(p):
        verts.append(tuple(float(x) for x in p)); return len(verts) - 1
    # node vertices + quads
    for nk, nd in nodes.items():
        nd['ci'] = addv(nd['c'])
        nd['gi'] = [addv(cn['g']) for cn in nd['corners']]
        for a in nd['arms']:
            a['mi'] = addv(a['mp'])
        k = len(nd['arms'])
        if k >= 3:
            for i, a in enumerate(nd['arms']):
                b = nd['arms'][(i + 1) % k]
                faces.append((nd['ci'], a['mi'], nd['gi'][a['gl']], b['mi']))
    def arm_of(nk, mk, end):
        for a in nodes[nk]['arms']:
            if a['mk'] == mk and a['end'] == end:
                return a
    info = {}
    for mk, m in members.items():
        pl, S = m['pl'], m['S']; L = S[-1]
        aA = arm_of(m['a'], mk, 'a'); ndA = nodes[m['a']]
        aB = arm_of(m['b'], mk, 'b') if m['b'] else None
        extA = aA['ext']; extB = aB['ext'] if aB else 0.0
        free = L - extA - extB
        padA = max(PAD_MIN, min(0.5 * SEG, 0.3 * free))
        padB = padA if aB else 0.0
        l0, l1 = extA + padA, L - extB - padB
        if l1 - l0 < MIN_SPAN:
            l0 = l1 = 0.5 * (l0 + l1)
            ns = 0
        else:
            ns = max(1, int(round((l1 - l0) / SEG)))
        base0 = mk[:-2] if mk.endswith('_b') else mk
        s_list = None
        if base0 in ZSTATIONS and aB is None:
            s_list = [float(np.interp(zz, pl[:, 2], S)) for zz in ZSTATIONS[base0]]
            s_list = [s for s in s_list if s >= l0 - 1e-6] + [L]
            ns = len(s_list) - 1
        rows = []
        # station row at node a: (left, centre, right)
        rows.append((ndA['gi'][aA['gl']], aA['mi'], ndA['gi'][aA['gr']]))
        Wprev = aA['perp']
        for j in range(ns + 1):
            s = s_list[j] if s_list else l0 + (l1 - l0) * j / max(ns, 1)
            p, t = at_len(pl, S, s)
            n = normal_at(m, nodes, s, L, m['hint'])
            base = mk[:-2] if mk.endswith('_b') else mk
            if base in NPROF:
                zs = [q[0] for q in NPROF[base]]
                ns_ = [unit(q[1]) for q in NPROF[base]]
                k_ = int(np.clip(np.searchsorted(zs, p[2]), 1, len(zs) - 1))
                f_ = float(np.clip((p[2] - zs[k_ - 1]) / max(zs[k_] - zs[k_ - 1], 1e-9), 0, 1))
                npf = unit((1 - f_) * ns_[k_ - 1] + f_ * ns_[k_])
                if mk.endswith('_b'):
                    npf = mirror_n(npf)
                na_ = ndA['n']
                if npf @ na_ < 0:
                    npf = -npf
                w_ = min(1.0, s / RAMP)
                if aB:
                    w_ = min(w_, (L - s) / RAMP)
                n = unit((1 - w_) * na_ + w_ * npf)
            W = unit(np.cross(n, t))
            if aB is None and j == ns and base in END_W:
                W = unit(mirror_n(END_W[base]) if mk.endswith('_b') else END_W[base])
            if W @ Wprev < 0:
                W = -W
            Wprev = W
            wa = min(1.0, s / RAMP); wb = min(1.0, (L - s) / RAMP) if aB else 1.0
            h = m['hn'] + (m['h'] - m['hn']) * min(wa, wb)
            if aB is None and base in FLARE:
                he_, lf_ = FLARE[base]
                h = h + float(np.clip((s - (L - lf_)) / lf_, 0, 1)) * (he_ - h)
            if base in HPROF:
                h = float(np.interp(p[2], [q[0] for q in HPROF[base]], [q[1] for q in HPROF[base]]))
            rows.append((addv(p + W * h), addv(p), addv(p - W * h)))
            if ns == 0:
                break
        if aB:
            ndB = nodes[m['b']]
            gl, gr = ndB['gi'][aB['gl']], ndB['gi'][aB['gr']]
            pm = aB['mp']
            if (np.array(verts[gl]) - pm) @ Wprev >= (np.array(verts[gr]) - pm) @ Wprev:
                rows.append((gl, aB['mi'], gr))
            else:
                rows.append((gr, aB['mi'], gl))
        for r0, r1 in zip(rows[:-1], rows[1:]):
            faces.append((r0[0], r0[1], r1[1], r1[0]))
            faces.append((r0[1], r0[2], r1[2], r1[1]))
        info[mk] = dict(L=round(float(L)), segments=len(rows) - 1)
    for st in STRIPS:
        P0 = np.array(st['P0'], float); P1 = np.array(st['P1'], float)
        t = unit(P1 - P0); W = unit(np.cross(st['n'], t)); ns = st['nseg']
        rows = []
        for j in range(ns + 1):
            p = P0 + (P1 - P0) * j / ns
            rows.append((addv(p + W * st['h']), addv(p - W * st['h'])))
        for r0, r1 in zip(rows[:-1], rows[1:]):
            faces.append((r0[0], r0[1], r1[1], r1[0]))
        info[st['name']] = dict(L=round(float(np.linalg.norm(P1 - P0)), 1), segments=ns)
    for pa in PATHS:
        P = np.asarray(pa['P'], float); H = np.broadcast_to(np.asarray(pa['h'], float), (len(P),))
        Ws = []
        for i in range(len(P)):
            if 'W' in pa:
                W = unit(pa['W'])
            else:
                t = unit(P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)])
                W = unit(np.cross(pa['n'], t))
            if Ws and W @ Ws[-1] < 0:
                W = -W
            Ws.append(W)
        rows = [(addv(p + W * h), addv(p), addv(p - W * h)) for p, h, W in zip(P, H, Ws)]
        for r0, r1 in zip(rows[:-1], rows[1:]):
            faces.append((r0[0], r0[1], r1[1], r1[0]))
            faces.append((r0[1], r0[2], r1[2], r1[1]))
        info[pa['name']] = dict(L=round(float(arclen(P)[-1]), 1), segments=len(P) - 1)
    # mesh
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.validate()
    ob = bpy.data.objects.get(name)
    if ob:
        bpy.data.objects.remove(ob, do_unlink=True)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    bm = bmesh.new(); bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    G = bpy.app.driver_namespace.setdefault('topo_state', {})
    G['nodes'] = nodes; G['members'] = members
    return ob, info


def mesh_stats(ob):
    bm = bmesh.new(); bm.from_mesh(ob.data)
    ne = [len(e.link_faces) for e in bm.edges]
    sides = [len(f.verts) for f in bm.faces]
    # bodies = connected face groups
    seen = set(); bodies = 0; body_of = {}
    for f in bm.faces:
        if f.index in seen:
            continue
        bodies += 1
        stack = [f]
        seen.add(f.index); body_of[f.index] = bodies - 1
        while stack:
            g = stack.pop()
            for e in g.edges:
                for h in e.link_faces:
                    if h.index not in seen:
                        seen.add(h.index); body_of[h.index] = bodies - 1; stack.append(h)
    res = dict(verts=len(bm.verts), faces=len(bm.faces), non_quads=sum(1 for s in sides if s != 4),
               edges_1face=ne.count(1), edges_2face=ne.count(2), edges_gt2=sum(1 for x in ne if x > 2),
               edges_0face=ne.count(0), bodies=bodies)
    # self-intersection (non-adjacent face pairs)
    tree = BVHTree.FromBMesh(bm)
    bm.faces.ensure_lookup_table()
    fv = [set(v.index for v in f.verts) for f in bm.faces]
    allp = [(i, j) for i, j in tree.overlap(tree) if i < j and not (fv[i] & fv[j])]
    bad = [(i, j) for i, j in allp if body_of[i] == body_of[j]]
    inter = {}
    for i, j in allp:
        if body_of[i] != body_of[j]:
            k = tuple(sorted((body_of[i], body_of[j]))); inter[str(k)] = inter.get(str(k), 0) + 1
    res['self_intersections'] = len(bad)
    res['bad_pairs'] = bad[:20]
    res['between_body_face_pairs'] = inter
    if res['edges_1face'] == 0 and res['edges_gt2'] == 0:
        res['volume_mm3'] = round(bm.calc_volume(signed=True))
    bm.free()
    return res


def map_radii(ob, keep=None):
    """A3: nearest-neighbour mapping MA vertex radius -> quad vertex (keep: optional MA vertex mask)."""
    MV, MR = ma_arrays()
    if keep is not None:
        MV, MR = MV[keep], MR[keep]
    kd = KDTree(len(MV))
    for i, p in enumerate(MV):
        kd.insert(p, i)
    kd.balance()
    me = ob.data
    r = []
    for v in me.vertices:
        _, idx, _ = kd.find(v.co)
        r.append(MR[idx])
    for nm in ('radius_mapped', 'radius'):
        if nm in me.attributes:
            me.attributes.remove(me.attributes[nm])
        at = me.attributes.new(nm, 'FLOAT', 'POINT')
        at.data.foreach_set('value', np.array(r, np.float32))
    return np.array(r)


def smooth_radii(ob, lam=0.5, iters=5):
    """A4: Laplacian smoothing of the radii over the quad mesh edges."""
    me = ob.data
    r = np.empty(len(me.vertices), np.float32)
    me.attributes['radius_mapped'].data.foreach_get('value', r)
    r = r.astype(float)
    ev = np.empty(len(me.edges) * 2, np.int32); me.edges.foreach_get('vertices', ev); ev = ev.reshape(-1, 2)
    n = len(r)
    deg = np.bincount(ev.ravel(), minlength=n).astype(float)
    for _ in range(iters):
        acc = np.zeros(n)
        np.add.at(acc, ev[:, 0], r[ev[:, 1]])
        np.add.at(acc, ev[:, 1], r[ev[:, 0]])
        mean = np.where(deg > 0, acc / np.maximum(deg, 1), r)
        r = r + lam * (mean - r)
    me.attributes['radius'].data.foreach_set('value', r.astype(np.float32))
    return r


def dilate_rim(src, name='Quad_volume', nseg=4, rim='semicircle'):
    """A6 dilation (+/- r along the vertex normal) and A7 rim (half circle of radius r)."""
    bm = bmesh.new(); bm.from_mesh(src.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    bm.verts.ensure_lookup_table(); bm.faces.ensure_lookup_table()
    rl = bm.verts.layers.float.get('radius')
    V = [np.array(v.co) for v in bm.verts]
    N = [np.array(v.normal) for v in bm.verts]
    R = [v[rl] for v in bm.verts]
    verts = []; faces = []
    def addv(p):
        verts.append(tuple(float(x) for x in p)); return len(verts) - 1
    top = [addv(V[i] + N[i] * R[i]) for i in range(len(V))]
    bot = [addv(V[i] - N[i] * R[i]) for i in range(len(V))]
    for f in bm.faces:
        ids = [v.index for v in f.verts]
        faces.append(tuple(top[i] for i in ids))
        faces.append(tuple(bot[i] for i in reversed(ids)))
    # rim
    bnd = [e for e in bm.edges if len(e.link_faces) == 1]
    tdir = {}
    for e in bnd:
        f = e.link_faces[0]
        a, b = e.verts
        d = unit(np.array(b.co) - np.array(a.co))
        o = unit(np.cross(d, np.array(f.normal)))
        mid = 0.5 * (np.array(a.co) + np.array(b.co))
        if o @ (mid - np.array(f.calc_center_median())) < 0:
            o = -o
        for v in (a, b):
            tdir[v.index] = tdir.get(v.index, np.zeros(3)) + o
    prof = {}
    for vi, t in tdir.items():
        n = N[vi]
        t = unit(t - n * (t @ n))
        col = [top[vi]]
        for j in range(1, nseg):
            if rim == 'semicircle':
                ph = math.pi / 2 - j * math.pi / nseg
                col.append(addv(V[vi] + R[vi] * (n * math.sin(ph) + t * math.cos(ph))))
            else:  # rectangular rim
                col.append(addv(V[vi] + R[vi] * (n * (1 - 2 * (j - 1) / max(nseg - 2, 1)) + t)))
        col.append(bot[vi])
        prof[vi] = col
    for e in bnd:
        f = e.link_faces[0]
        loop = [v.index for v in f.verts]
        a, b = e.verts[0].index, e.verts[1].index
        ia = loop.index(a)
        if loop[(ia + 1) % len(loop)] != b:
            a, b = b, a
        Pa, Pb = prof[a], prof[b]
        for j in range(nseg):
            faces.append((Pb[j], Pa[j], Pa[j + 1], Pb[j + 1]))
    bm.free()
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.validate()
    ob = bpy.data.objects.get(name)
    if ob:
        bpy.data.objects.remove(ob, do_unlink=True)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def clamp_to_box(ob, lo, hi, mode='move', mask=None):
    """[own] keep dilation (+/- r n) and rim (r, semicircle) inside [lo, hi]:
    mode 'move' shifts vertices (A5b), mode 'radius' caps the radius (A5a); mask: vertex indices to treat."""
    bm = bmesh.new(); bm.from_mesh(ob.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    rl = bm.verts.layers.float.get('radius')
    tdir = {}
    for e in bm.edges:
        if len(e.link_faces) != 1:
            continue
        f = e.link_faces[0]; a, b = e.verts
        d = unit(np.array(b.co) - np.array(a.co))
        o = unit(np.cross(d, np.array(f.normal)))
        mid = 0.5 * (np.array(a.co) + np.array(b.co))
        if o @ (mid - np.array(f.calc_center_median())) < 0:
            o = -o
        for v in (a, b):
            tdir[v.index] = tdir.get(v.index, np.zeros(3)) + o
    moved = []
    for v in bm.verts:
        if mask is not None and v.index not in mask:
            continue
        n = np.array(v.normal); r = v[rl]
        t = tdir.get(v.index)
        if t is not None:
            t = unit(t - n * (t @ n))
        p = np.array(v.co)
        r0 = r
        for ax in range(3):
            up = abs(n[ax]); dn = abs(n[ax])
            if t is not None:
                up = max(up, math.hypot(n[ax], max(t[ax], 0.0)))
                dn = max(dn, math.hypot(n[ax], max(-t[ax], 0.0)))
            if mode == 'radius':
                if up > 1e-9:
                    r = min(r, (hi[ax] - p[ax]) / up)
                if dn > 1e-9:
                    r = min(r, (p[ax] - lo[ax]) / dn)
                continue
            q = min(max(p[ax], lo[ax] + r * dn), hi[ax] - r * up)
            if abs(q - p[ax]) > 1e-9:
                moved.append((v.index, ax, round(float(q - p[ax]), 3)))
                p[ax] = q
        if mode == 'radius':
            if r < r0 - 1e-9:
                moved.append((v.index, 'r', round(float(r0), 3), round(float(r), 3)))
                v[rl] = r
        else:
            v.co = Vector(p)
    bm.to_mesh(ob.data); bm.free()
    return moved
