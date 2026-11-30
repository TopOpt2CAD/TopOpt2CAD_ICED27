import adsk.core, adsk.fusion, math, itertools
REPO = 'C:/path/to/experiments/'  # absolute path of this repository; Fusion executes the script without __file__

STL = REPO + r'benchmarks/02_footbridge/stage0_input/non_design.stl'
NAME = 'ND_deck'


def run(_context: str):
    app = adsk.core.Application.get()
    design = adsk.fusion.Design.cast(app.activeProduct)
    root = design.rootComponent
    # B4 import of the project input (mesh record)
    mb = root.meshBodies.add(STL, adsk.fusion.MeshUnits.MillimeterMeshUnit).item(0)
    mb.name = 'non_design_mesh'
    tm = mb.displayMesh
    c = tm.nodeCoordinatesAsDouble; idx = tm.nodeIndices
    key = {}; P = []; remap = []
    for i in range(len(c) // 3):
        k = (round(c[3 * i], 5), round(c[3 * i + 1], 5), round(c[3 * i + 2], 5))
        if k not in key:
            key[k] = len(P); P.append(k)
        remap.append(key[k])
    T = [tuple(remap[idx[3 * f + j]] for j in range(3)) for f in range(len(idx) // 3)]
    groups = {}
    for t in T:
        a, b, cc = (P[i] for i in t)
        u = [b[i] - a[i] for i in range(3)]; v = [cc[i] - a[i] for i in range(3)]
        n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
        ar = math.sqrt(sum(x * x for x in n)) / 2
        if ar < 1e-12:
            continue
        n = tuple(round(x / (2 * ar), 3) for x in n)
        d = round(sum(n[i] * a[i] for i in range(3)), 4)
        g = groups.setdefault((n, d), [0.0, []]); g[0] += ar; g[1].append(t)
    print('B4 planar groups', len(groups))
    for (n, d), (ar, tl) in sorted(groups.items(), key=lambda kv: -kv[1][0]):
        print('   normal', n, 'offset cm', d, 'area mm2', round(ar * 100), 'tris', len(tl))
    if any(sum(1 for x in n if abs(x) > 0.999) != 1 for n, d in groups):
        raise RuntimeError('non axis-aligned face')
    ycaps = [k for k in groups if abs(k[0][1]) > 0.999]
    if len(ycaps) != 2:
        raise RuntimeError('not a prism along y')
    y0 = min(-k[1] if k[0][1] < 0 else k[1] for k in ycaps)
    y1 = max(-k[1] if k[0][1] < 0 else k[1] for k in ycaps)
    cap = [k for k in ycaps if k[0][1] < 0][0]
    # boundary loop of the -y cap face (edges used by one triangle)
    cnt = {}
    for t in groups[cap][1]:
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            e = (min(a, b), max(a, b)); cnt[e] = cnt.get(e, 0) + 1
    bnd = [e for e, k in cnt.items() if k == 1]
    nb = {}
    for a, b in bnd:
        nb.setdefault(a, []).append(b); nb.setdefault(b, []).append(a)
    start = bnd[0][0]; loop = [start]; prev = None; cur = start
    while True:
        nxt = [x for x in nb[cur] if x != prev][0]
        if nxt == start:
            break
        loop.append(nxt); prev, cur = cur, nxt
    pts = [(P[i][0], P[i][2]) for i in loop]
    # drop collinear points
    poly = []
    for i in range(len(pts)):
        a, b, cc = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
        cr = (b[0] - a[0]) * (cc[1] - b[1]) - (b[1] - a[1]) * (cc[0] - b[0])
        if abs(cr) > 1e-9:
            poly.append(b)
    print('  prism y', y0 * 10, '..', y1 * 10, 'mm; xz outline (mm):', [(round(10 * x, 3), round(10 * z, 3)) for x, z in poly])
    mb.isLightBulbOn = False
    # analytic solid from the planar faces: outline sketch on the y0 plane + extrude
    pin = root.constructionPlanes.createInput()
    pin.setByOffset(root.xZConstructionPlane, adsk.core.ValueInput.createByReal(0.0))
    sk = root.sketches.add(root.xZConstructionPlane); sk.name = NAME + '_sketch'
    sp = [sk.modelToSketchSpace(adsk.core.Point3D.create(x, y0, z)) for x, z in poly]
    lines = sk.sketchCurves.sketchLines
    for i in range(len(sp)):
        lines.addByTwoPoints(sp[i], sp[(i + 1) % len(sp)])
    prof = sk.profiles.item(0)
    ex = root.features.extrudeFeatures
    ei = ex.createInput(prof, adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
    ei.setDistanceExtent(False, adsk.core.ValueInput.createByReal(y1 - y0))
    f = ex.add(ei)
    b = f.bodies.item(0)
    if b.boundingBox.minPoint.y < y0 - 1e-6:
        f.deleteMe()
        ei = ex.createInput(prof, adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        ei.setDistanceExtent(False, adsk.core.ValueInput.createByReal(-(y1 - y0)))
        f = ex.add(ei); b = f.bodies.item(0)
    f.name = NAME; b.name = NAME
    bb = b.boundingBox
    print('  ', NAME, 'faces', b.faces.count, 'types', sorted(set(b.faces.item(j).geometry.surfaceType for j in range(b.faces.count))),
          'vol mm3', round(b.volume * 1000), 'mesh vol mm3', round(mb.volume * 1000),
          'bbox mm', [round(10 * x, 3) for x in (bb.minPoint.x, bb.minPoint.y, bb.minPoint.z, bb.maxPoint.x, bb.maxPoint.y, bb.maxPoint.z)])
    # B3 check: overlap volume of every pair of bodies
    tmp = adsk.fusion.TemporaryBRepManager.get()
    bodies = [root.bRepBodies.item(i) for i in range(root.bRepBodies.count)]
    for x, y in itertools.combinations(bodies, 2):
        a = tmp.copy(x); t = tmp.copy(y)
        ok = tmp.booleanOperation(a, t, adsk.fusion.BooleanTypes.IntersectionBooleanType)
        vol = a.volume * 1000 if ok else 0.0
        lumps = [round(a.lumps.item(i).volume * 1000, 1) for i in range(a.lumps.count)] if ok and vol > 0 else []
        print('  overlap', x.name, 'x', y.name, 'mm3', round(vol, 1), 'lumps', lumps)
