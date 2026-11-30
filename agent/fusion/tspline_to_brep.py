import adsk.core, adsk.fusion
REPO = 'C:/path/to/experiments/'  # absolute path of this repository; Fusion executes the script without __file__

OBJ = REPO + r'benchmarks/01_l_bracket/stage3_quad_mesh/quad_volume.obj'
SCR = REPO + 'work/'

HEAD = "#TS0200\n\ndegree 3\ncap-type G1CAPS\nstar-smoothness 0\nunits 1 meters\nend-conditions SUBD_CREASES\nstar-knot-rule NURCCS\n"
TAIL = "\ntol 1.00000000000000008e-05\ngeom-tol 1.00000000000000008e-05\nver 992\nbehavior-version 14.2.0\ncompat-version 13.3.0\n"


def weld(coords, quads):
    key = {}
    remap = []
    pts = []
    for i in range(len(coords) // 3):
        k = (round(coords[3 * i], 6), round(coords[3 * i + 1], 6), round(coords[3 * i + 2], 6))
        if k not in key:
            key[k] = len(pts); pts.append(k)
        remap.append(key[k])
    Q = [tuple(remap[quads[4 * f + j]] for j in range(4)) for f in range(len(quads) // 4)]
    return pts, Q


def shells(Q):
    parent = {}
    def find(a):
        while parent.setdefault(a, a) != a:
            parent[a] = parent[parent[a]]; a = parent[a]
        return a
    for q in Q:
        for v in q[1:]:
            ra, rb = find(q[0]), find(v)
            if ra != rb:
                parent[ra] = rb
    groups = {}
    for fi, q in enumerate(Q):
        groups.setdefault(find(q[0]), []).append(fi)
    return list(groups.values())


def signed_volume(pts, Q):
    v = 0.0
    for q in Q:
        for a, b, c in ((q[0], q[1], q[2]), (q[0], q[2], q[3])):
            p, r, s = pts[a], pts[b], pts[c]
            v += (p[0] * (r[1] * s[2] - r[2] * s[1]) - p[1] * (r[0] * s[2] - r[2] * s[0]) + p[2] * (r[0] * s[1] - r[1] * s[0])) / 6.0
    return v


def tsm_text(pts, Q):
    # TSM face loops run clockwise w.r.t. the outward normal -> reverse outward-CCW quads
    vid = {}
    P = []
    F = []
    for q in Q:
        loop = []
        for v in reversed(q):
            if v not in vid:
                vid[v] = len(P); P.append(pts[v])
            loop.append(vid[v])
        F.append(loop)
    nl = 4 * len(F)
    nxt = [0] * nl; prv = [0] * nl; ver = [0] * nl; fac = [0] * nl
    directed = {}
    for f, loop in enumerate(F):
        for k in range(4):
            l = 4 * f + k
            nxt[l] = 4 * f + (k + 1) % 4
            prv[l] = 4 * f + (k - 1) % 4
            ver[l] = loop[k]
            fac[l] = f
            directed[(loop[k - 1], loop[k])] = l
    twin = [-1] * nl; edge = [-1] * nl; elink = []
    for (a, b), l in directed.items():
        t = directed.get((b, a))
        if t is None:
            raise RuntimeError('open edge %d-%d' % (a, b))
        twin[l] = t
        if edge[l] < 0:
            edge[l] = edge[t] = len(elink); elink.append(l)
    vlink = [-1] * len(P)
    for l in range(nl):
        if vlink[ver[l]] < 0:
            vlink[ver[l]] = l
    out = [HEAD]
    out += ['f %d 0\n' % (4 * f) for f in range(len(F))]
    out += ['e %d 1\n' % l for l in elink]
    out += ['v %d NORTH\n' % l for l in vlink]
    out += ['l %d %d %d %d %d %d 0\n' % (nxt[l], prv[l], twin[l], ver[l], fac[l], edge[l]) for l in range(nl)]
    out += ['0g %.9g %.9g %.9g 1\n' % p for p in P]
    out.append(TAIL)
    return ''.join(out), len(P), len(F), len(elink)


def run(_context: str):
    app = adsk.core.Application.get()
    design = adsk.fusion.Design.cast(app.activeProduct)
    root = design.rootComponent
    while root.features.formFeatures.count:
        root.features.formFeatures.item(0).deleteMe()
    # B1 import
    mbl = root.meshBodies.add(OBJ, adsk.fusion.MeshUnits.MillimeterMeshUnit)
    print('B1 mesh bodies', mbl.count)
    ts_bodies = []
    ff = root.features.formFeatures.add()
    ff.startEdit()
    for i in range(mbl.count):
        mb = mbl.item(i)
        mb.name = 'quad_volume_mesh_%d' % i
        pm = mb.mesh
        print('  mesh', mb.name, 'nodes', pm.nodeCount, 'quads', pm.quadCount, 'tris', pm.triangleCount,
              'polys', pm.polygonCount, 'closed', mb.isClosed, 'vol cm3', round(mb.volume, 1))
        pts, Q = weld(pm.nodeCoordinatesAsDouble, pm.quadNodeIndices)
        for si, fl in enumerate(shells(Q)):
            Qs = [Q[f] for f in fl]
            if signed_volume(pts, Qs) < 0:
                Qs = [tuple(reversed(q)) for q in Qs]
            txt, nv, nf, ne = tsm_text(pts, Qs)
            open(SCR + 'shell_%d_%d.tsm' % (i, si), 'w').write(txt)
            tb = ff.tSplineBodies.addByTSMDescription(txt)
            print('  B2 shell', si, 'V', nv, 'F', nf, 'E', ne, 'Euler', nv - ne + nf, '-> tspline', tb is not None)
            if tb:
                tb.name = 'design_tspline_%d' % si
                ts_bodies.append(tb)
    ff.finishEdit()
    mbl.item(0).isLightBulbOn = False
    # B3 analytic surfaces
    print('B3 form bodies', ff.bodies.count)
    st = {}
    for i in range(ff.bodies.count):
        b = ff.bodies.item(i)
        b.name = 'design_%d' % i
        for j in range(b.faces.count):
            t = b.faces.item(j).geometry.surfaceType
            st[t] = st.get(t, 0) + 1
        bb = b.boundingBox
        print('  ', b.name, 'solid', b.isSolid, 'lumps', b.lumps.count, 'shells', b.shells.count, 'faces', b.faces.count,
              'vol mm3', round(b.volume * 1000), 'bbox mm', [round(10 * x, 1) for x in (bb.minPoint.x, bb.minPoint.y, bb.minPoint.z, bb.maxPoint.x, bb.maxPoint.y, bb.maxPoint.z)])
    print('  surface types', st)
