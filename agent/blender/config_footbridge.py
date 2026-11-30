# footbridge (02) topology = manual interpretation of the MA; exec'd after quadtopo.py in the same namespace
Y0 = 80.0
FRONT_NODES = {'N1': (41, 5, 40.5), 'N2': (74, 4.5, 67), 'N3': (138, 6, 83),
               'N3p': (261, 6, 82), 'N2p': (326, 4.6, 67), 'N1p': (358, 5, 39)}
SHARED_NODES = {}
NODE_NORMAL = {k: (0, 1, 0) for k in FRONT_NODES}
ZF = 9.0   # foot ends inside the deck (non-design z 5..10)
FREE_ENDS = {'af': (15, 5, 9.6), 'l1': (57, 5, ZF), 'l2': (102, 5, ZF), 'l3': (163, 5, ZF),
             'l3p': (237, 5, ZF), 'l2p': (298, 5, ZF), 'l1p': (343, 5, ZF), 'afp': (385, 5, 9.6)}
FRONT_MEMBERS = {
    'af':   ('N1', None, 7, None),
    'l1':   ('N1', None, 3, None),
    'a12':  ('N1', 'N2', 6, None),
    'l2':   ('N2', None, 2.5, None),
    'a23':  ('N2', 'N3', 4, None),
    'l3':   ('N3', None, 3, None),
    'crown': ('N3', 'N3p', 0.5, None),
    'l3p':  ('N3p', None, 3, None),
    'a23p': ('N2p', 'N3p', 4, None),
    'l2p':  ('N2p', None, 2.5, None),
    'a12p': ('N1p', 'N2p', 6, None),
    'l1p':  ('N1p', None, 3, None),
    'afp':  ('N1p', None, 7, None),
}
SHARED_MEMBERS = {}
FIXED_NODES = {}
END_W = {k: (1, 0, 0) for k in FREE_ENDS}
ARM_S = 12.0; SEG = 20.0; RAMP = 20.0; MARGIN = 1.0; R_GAP = 4.5
REF_RAD = 6.0; REF_SLAB = 2.5; STEP = 3.0; NODE_RAD = 7.0; RAD_EST = 8.0
PAD_MIN = 3.0; MIN_SPAN = 3.0; SM_MIN = 2.5
REFINE_ZMIN = 11.0   # deck MA (non-design) is not used to place quads
STRIPS = []
XMIRROR = 400.0
XPAIR_NODES = {'N1p': 'N1', 'N2p': 'N2', 'N3p': 'N3'}
XPAIR_MEMBERS = {'af' + 'p': 'af', 'l1p': 'l1', 'a12p': 'a12', 'l2p': 'l2', 'a23p': 'a23', 'l3p': 'l3'}
XSYM_MEMBERS = ['crown']
GAP_H = lambda a, b: 0.5 * (a + b)
