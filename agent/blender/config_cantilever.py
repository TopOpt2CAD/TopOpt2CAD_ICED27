# 04_cantilever topology (manual interpretation), exec'd after quadtopo.py in the same namespace.
# Web: four X nodes in the vertical plane y = 25 (normal +y); each arm twists into a strip that spans y
# (like the MA of the diagonals) and ends inside the chord volume -> option b) separate bodies [own].
# Chords: one horizontal 2-lane ribbon (spans y) from the wall along the top chord, around the tip and
# back along the bottom chord (folded C, one body) [own].
Y0 = 50.0
FRONT_NODES = {}; FRONT_MEMBERS = {}; FIXED_NODES = {}
SHARED_NODES = {'X1': (47, 25, 25), 'X2': (104.7, 25, 25), 'X3': (145.3, 25, 25), 'X4': (195.3, 25, 25)}
NODE_NORMAL = {k: (0, 1, 0) for k in SHARED_NODES}
ZT, ZB = 46.0, 4.0   # arm free ends inside the top / bottom chord volume [own]
_ends = {'X1': (26.5, 62.2), 'X2': (82.0, 117.5), 'X3': (127.5, 159.3), 'X4': (171.5, 208.6)}  # (left x, right x) from the MA
FREE_ENDS = {}; SHARED_MEMBERS = {}
HA = 1.0   # arm half width (strip spans y) [own]
for k, (xl, xr) in _ends.items():
    P = np.array(SHARED_NODES[k], float)
    for nm, x, z in (('tl', xl, ZT), ('tr', xr, ZT), ('bl', xl, ZB), ('br', xr, ZB)):
        E = np.array((x, 25.0, z)); t = unit(E - P)
        FREE_ENDS[k + nm] = tuple(E)
        SHARED_MEMBERS[k + nm] = (k, None, HA, (-t[2], 0.0, t[0]))
END_W = {m: (0, 1, 0) for m in FREE_ENDS}
ARM_S = 8.0; SEG = 10.0; RAMP = 12.0; MARGIN = 0.5; R_GAP = 2.5
REF_RAD = 3.0; REF_SLAB = 1.2; STEP = 3.0; NODE_RAD = 4.0; RAD_EST = 5.0
PAD_MIN = 2.0; MIN_SPAN = 2.0; SM_MIN = 2.0
GAP_H = lambda a, b: 0.5 * (a + b)
REFINE_ZMIN = None
REFINE_KEEP = lambda M: (M[:, 2] > 6.5) & (M[:, 2] < 43.5) & (M[:, 0] > 4) & (M[:, 0] < 247)   # web MA only [own]
STRIPS = []
XMIRROR = None; XPAIR_NODES = {}; XPAIR_MEMBERS = {}; XSYM_MEMBERS = []

# chord path: x stations on the straight chords, z and half width h read from the chord-sheet MA
XW = 3.0          # chord end inside the wall plate (x 0..3.125); rim r must stay at x >= 0 [own]
SLOPE_TOP = [(212.0, None), (220.0, 44.0), (233.6, 37.0), (244.0, 31.0), (250.5, 26.5)]   # MA centre line of the sloped chord


def chord_path(MV, MR, nseg_straight=20):
    def sheet(xs, top):
        m = (np.abs(MV[:, 0] - xs) < 2.5) & (np.abs(MV[:, 1] - 25) < 5.0)
        m &= (MV[:, 2] > 45.0) if top else (MV[:, 2] < 5.0)
        return float(np.median(MV[m, 2]))
    def half_w(p, t):
        rel = MV - p
        s = rel @ t
        perp = rel - np.outer(s, t); perp[:, 1] = 0
        m = (np.abs(s) < 2.5) & (np.linalg.norm(perp, axis=1) < 1.2)
        if m.sum() < 5:
            return 0.6
        y = MV[m, 1]
        return float(np.clip(0.5 * (np.percentile(y, 98) - np.percentile(y, 2)), 0.6, 4.2))
    xs = np.linspace(XW, SLOPE_TOP[0][0], nseg_straight + 1)
    out = []
    for top in (True, False):
        zs = np.array([sheet(x, top) for x in xs])
        zs[1:-1] = 0.25 * zs[:-2] + 0.5 * zs[1:-1] + 0.25 * zs[2:]
        pts = [(x, 25.0, z) for x, z in zip(xs, zs)]
        for x, z in SLOPE_TOP[1:]:
            pts.append((x, 25.0, z if top else 50.0 - z))
        out.append(np.array(pts))
    P = np.vstack([out[0], out[1][::-1]])
    H = []
    for i, p in enumerate(P):
        t = unit(P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)])
        H.append(half_w(p, t))
    return P, np.array(H)
