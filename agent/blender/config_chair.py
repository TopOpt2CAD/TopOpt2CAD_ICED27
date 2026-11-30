# 03_chair topology (manual interpretation), exec'd after quadtopo.py in the same namespace. Left half is
# modelled, the right half is its mirror image at x = 152.4 [own].
#  rear assembly (one body per side): rear knee node RK (Y split, plane ~yz) with arms
#    RL0 (down to the rear foot pad), RD (forward-diagonal leg, flares in x into the seat plate),
#    RVP (vertical rear strip, passes the seat level and becomes the backrest post; its sheet turns from
#    the xz plane (normal y) to a diagonal plane and to the yz plane (normal x) near the top bar).
#  FL: front leg, free strip from the front foot pad into the seat plate (separate body).
#  SB: seat rear extension, horizontal strip from the seat plate into the post -> b) separate body.
#  TB: top beam, horizontal U-strip behind the top bar between both post tops -> b) separate body.
Y0 = 304.8; MAXIS = 0
FRONT_NODES = {'RK': (27, 312, 150)}
SHARED_NODES = {}; SHARED_MEMBERS = {}; FIXED_NODES = {}
NODE_NORMAL = {}
FREE_ENDS = {'RL0': (12.7, 342.9, 13.5), 'RD': (75, 208, 440), 'RVP': (14, 312, 752)}
FRONT_MEMBERS = {
    'RL0': ('RK', None, 6, (1, 0, 0)),
    'RD':  ('RK', None, 4, (0, 0.96, 0.29)),
    'RVP': ('RK', None, 14, None),
}
VIA = {'RVP': [(29, 343, 260), (34, 347, 400), (48, 336, 490), (33, 329, 560), (22, 328, 640), (12, 326, 700), (13, 326, 736.8)]}
# post top: kinks forward above z = 736.6 into the top bar; below it stays behind y = 304.8 (free space) [own]
ZSTATIONS = {'RVP': [215, 270, 330, 395, 450, 495, 545, 600, 655, 700, 736.8]}
FLARE = {'RL0': (0.5, 40.0), 'RD': (25.0, 80.0)}
NPROF = {'RVP': [(250, (0, 1, 0)), (520, (0, 1, 0)), (620, (0.71, 0.71, 0)), (700, (1, 0, 0)), (760, (1, 0, 0))]}
HPROF = {'RVP': [(200, 8), (300, 14), (430, 16), (480, 34), (530, 24), (600, 14), (680, 9), (760, 9)]}
END_W = {'RL0': (0, 1, 0), 'RD': (1, 0, 0), 'RVP': (0, 1, 0)}
ARM_S = 60.0; SEG = 60.0; RAMP = 100.0; MARGIN = 3.0; R_GAP = 15.0
REF_RAD = 15.0; REF_SLAB = 6.0; STEP = 15.0; NODE_RAD = 20.0; RAD_EST = 25.0
PAD_MIN = 10.0; MIN_SPAN = 10.0; SM_MIN = 10.0
GAP_H = lambda a, b: 0.5 * (a + b)
XMIRROR = None; XPAIR_NODES = {}; XPAIR_MEMBERS = {}; XSYM_MEMBERS = []
REFINE_ZMIN = None

PADS = [((0, 0), (25.4, 25.4)), ((0, 330.2), (25.4, 355.6)), ((279.4, 0), (304.8, 25.4)), ((279.4, 330.2), (304.8, 355.6))]


def nd_mask(M):
    """MA vertices inside the non-design solids (foot pads, seat plate, top bar)"""
    x, y, z = M[:, 0], M[:, 1], M[:, 2]
    m = (z >= 444.5) & (z <= 457.2) & (y <= 304.8)
    m |= (y >= 292.1) & (y <= 304.8) & (z >= 736.6)
    for (x0, y0), (x1, y1) in PADS:
        m |= (x >= x0) & (x <= x1) & (y >= y0) & (y <= y1) & (z <= 12.7)
    return m


REFINE_KEEP = lambda M: ~nd_mask(M)


def mx(p):
    p = np.array(p, float).copy(); p[..., 0] = 304.8 - p[..., 0]; return p


def make_extras(MV):
    keep = ~nd_mask(MV)
    MVk = MV[keep]
    # front leg: stations from the MA centre line, ends fixed in the foot pad / seat plate
    FLP = np.array([(12.7, 12.7, 13.5), (21, 24, 90), (32, 32, 170), (44, 44, 250), (56, 52, 330), (62, 62, 390), (68, 68, 440)], float)
    for i in range(1, len(FLP) - 1):
        t = unit(FLP[i + 1] - FLP[i - 1])
        FLP[i] = refine_point(MVk, FLP[i], t, rad=20.0, slab=8.0)
    FLH = [0.5, 3, 3, 3, 4, 12, 25]
    nfl = unit((1, -1, 0))
    TB = np.array([(16, 318), (50, 337), (95, 346), (152.4, 348), (209.8, 346), (254.8, 337), (288.8, 318)], float)
    TB = np.c_[TB, np.full(len(TB), 755.5)]   # band at the back face of the design space: h small so h + r fits [own]
    paths = [dict(name='FL', P=FLP, n=nfl, h=FLH),
             dict(name='FL_b', P=mx(FLP), n=mirror_n(nfl), h=FLH),
             dict(name='TB', P=TB, n=(0, 0, 1), h=1.0)]
    sb = dict(name='SB', P0=(46, 298, 450.85), P1=(46, 334, 450.85), n=(0, 0, 1), h=30.0, nseg=2)
    sbb = dict(name='SB_b', P0=tuple(mx(sb['P0'])), P1=tuple(mx(sb['P1'])), n=(0, 0, 1), h=30.0, nseg=2)
    return paths, [sb, sbb]
