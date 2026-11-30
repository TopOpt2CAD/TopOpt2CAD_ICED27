import adsk.core, adsk.fusion, math, itertools
REPO = 'C:/path/to/experiments/'  # absolute path of this repository; Fusion executes the script without __file__

STL = REPO + r'benchmarks/04_cantilever/stage0_input/non_design.stl'
RENAME = {'design_0': 'web_X1', 'design_1': 'web_X2', 'design_2': 'web_X3', 'design_3': 'web_X4', 'design_4': 'chord'}


def box_name(lo, hi):
    return 'ND_wall' if hi[0] < 0.5 else 'ND_load_block'   # cm


def planar_groups(coords, tris):
    pts = [(coords[3 * i], coords[3 * i + 1], coords[3 * i + 2]) for i in range(len(coords) // 3)]
    key = {}; remap = []
    for p in pts:
        k = tuple(round(c, 5) for c in p)
        remap.append(key.setdefault(k, len(key)))
    T = [tuple(remap[tris[3 * f + j]] for j in range(3)) for f in range(len(tris) // 3)]
    P = [None] * len(key)
    for p, r in zip(pts, remap):
        P[r] = p
    parent = list(range(len(P)))
    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]; a = parent[a]
        return a
    for t in T:
        for v in t[1:]:
            ra, rb = find(t[0]), find(v)
            if ra != rb:
                parent[ra] = rb
    comps = {}
    for t in T:
        comps.setdefault(find(t[0]), []).append(t)
    out = []
    for tl in comps.values():
        groups = {}
        for a, b, c in tl:
            pa, pb, pc = P[a], P[b], P[c]
            u = [pb[i] - pa[i] for i in range(3)]; v = [pc[i] - pa[i] for i in range(3)]
            n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
            ar = math.sqrt(sum(x * x for x in n)) / 2
            if ar < 1e-12:
                continue
            n = [x / (2 * ar) for x in n]
            nk = tuple(round(x, 3) for x in n)
            d = round(sum(n[i] * pa[i] for i in range(3)), 4)
            g = groups.setdefault((nk, d), [0.0, 0])
            g[0] += ar; g[1] += 1
        out.append(groups)
    return out


def run(_context: str):
    app = adsk.core.Application.get()
    design = adsk.fusion.Design.cast(app.activeProduct)
    root = design.rootComponent
    for a, b in RENAME.items():
        bd = root.bRepBodies.itemByName(a)
        if bd:
            bd.name = b
    mb = root.meshBodies.add(STL, adsk.fusion.MeshUnits.MillimeterMeshUnit).item(0)
    mb.name = 'non_design_mesh'
    tm = mb.displayMesh
    comps = planar_groups(tm.nodeCoordinatesAsDouble, tm.nodeIndices)
    print('B4 STL components', len(comps))
    boxes = []
    for ci, groups in enumerate(comps):
        lo = [None] * 3; hi = [None] * 3
        print('  comp', ci, 'planar groups', len(groups))
        for (nk, d), (ar, nt) in sorted(groups.items(), key=lambda kv: -kv[1][0]):
            print('    normal', nk, 'offset mm', round(10 * d, 3), 'area mm2', round(ar * 100, 1), 'tris', nt)
            ax = [i for i in range(3) if abs(nk[i]) > 0.999]
            if len(ax) != 1:
                raise RuntimeError('non axis-aligned plane %s' % (nk,))
            i = ax[0]
            if nk[i] > 0:
                hi[i] = d
            else:
                lo[i] = -d
        if len(groups) != 6 or None in lo or None in hi:
            raise RuntimeError('component %d is not a box' % ci)
        boxes.append((lo, hi))
    mb.isLightBulbOn = False
    for lo, hi in boxes:
        nm = box_name(lo, hi)
        pin = root.constructionPlanes.createInput()
        pin.setByOffset(root.xYConstructionPlane, adsk.core.ValueInput.createByReal(lo[2]))
        pl = root.constructionPlanes.add(pin); pl.name = nm + '_plane'; pl.isLightBulbOn = False
        sk = root.sketches.add(pl); sk.name = nm + '_sketch'
        p0 = sk.modelToSketchSpace(adsk.core.Point3D.create(lo[0], lo[1], lo[2]))
        p1 = sk.modelToSketchSpace(adsk.core.Point3D.create(hi[0], hi[1], lo[2]))
        sk.sketchCurves.sketchLines.addTwoPointRectangle(p0, p1)
        ext = root.features.extrudeFeatures.addSimple(sk.profiles.item(0), adsk.core.ValueInput.createByReal(hi[2] - lo[2]),
                                                      adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        ext.name = nm
        b = ext.bodies.item(0); b.name = nm
        bb = b.boundingBox
        print('  ', nm, 'faces', b.faces.count, 'types', sorted(set(b.faces.item(j).geometry.surfaceType for j in range(b.faces.count))),
              'vol mm3', round(b.volume * 1000, 2), 'bbox mm', [round(10 * x, 3) for x in (bb.minPoint.x, bb.minPoint.y, bb.minPoint.z, bb.maxPoint.x, bb.maxPoint.y, bb.maxPoint.z)])
    print('  mesh vol mm3', round(mb.volume * 1000, 2))
    tmp = adsk.fusion.TemporaryBRepManager.get()
    bodies = [root.bRepBodies.item(i) for i in range(root.bRepBodies.count)]
    for x, y in itertools.combinations(bodies, 2):
        a = tmp.copy(x); t = tmp.copy(y)
        ok = tmp.booleanOperation(a, t, adsk.fusion.BooleanTypes.IntersectionBooleanType)
        vol = a.volume * 1000 if ok else 0.0
        lumps = [round(a.lumps.item(i).volume * 1000, 1) for i in range(a.lumps.count)] if ok and vol > 0 else []
        if vol > 0:
            print('  overlap', x.name, 'x', y.name, 'mm3', round(vol, 1), 'lumps', lumps)
    print('  (pairs not listed: no overlap)')
