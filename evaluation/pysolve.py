"""Linear-elastic C3D10 solve of a CalculiX deck written by stiff.py (same nodes, elements, FIXED set, CLOADs).
4-point Gauss rule as CalculiX; CG with smoothed-aggregation AMG (rigid-body near-null space).
usage: python pysolve.py deck.inp [rtol]  -> prints JSON with compliance F^T u (J)"""
import json, sys, time
import numpy as np
import scipy.sparse as sp
import pyamg

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
deck = sys.argv[1]
rtol = float(sys.argv[2]) if len(sys.argv) > 2 else 1e-9
t0 = time.time()
lines = open(deck).read().split("\n")
nodes, elems, fixed, loads, E, nu = {}, [], [], [], None, None
i, sec = 0, None
while i < len(lines):
    ln = lines[i].strip()
    if ln.startswith("*"):
        up = ln.upper()
        sec = ("node" if up == "*NODE" else "elem" if up.startswith("*ELEMENT") else
               "fixed" if up.startswith("*NSET,NSET=FIXED") else "cload" if up.startswith("*CLOAD") else
               "elastic" if up.startswith("*ELASTIC") else None)
    elif ln and sec:
        a = ln.split(",")
        if sec == "node": nodes[int(a[0])] = (float(a[1]), float(a[2]), float(a[3]))
        elif sec == "elem": elems.append([int(v) for v in a[1:]])
        elif sec == "fixed": fixed += [int(v) for v in a if v.strip()]
        elif sec == "cload": loads.append((int(a[0]), int(a[1]), float(a[2])))
        elif sec == "elastic": E, nu = float(a[0]), float(a[1]); sec = None
    i += 1
ids = np.array(sorted(nodes)); n = len(ids)
pos = np.full(ids.max() + 1, -1); pos[ids] = np.arange(n)
X = np.array([nodes[k] for k in ids])
T = pos[np.array(elems)]                      # (ne,10), Abaqus order
ne = len(T)
t_read = time.time() - t0
print(f"read {n} nodes {ne} elems in {t_read:.0f}s", file=sys.stderr, flush=True)

# shape-function derivatives w.r.t. (xi, eta, zeta) at the 4 Gauss points; L1 = 1-xi-eta-zeta
a, b = 0.5854101966249685, 0.1381966011250105
GP = [(b, b, b), (a, b, b), (b, a, b), (b, b, a)]   # (xi, eta, zeta), weight 1/24
def dN(xi, eta, zeta):
    L = np.array([1 - xi - eta - zeta, xi, eta, zeta])
    dL = np.array([[-1, -1, -1], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float)
    d = np.zeros((10, 3))
    for k in range(4):
        d[k] = (4 * L[k] - 1) * dL[k]
    for m, (p, q) in zip(range(4, 10), [(0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3)]):
        d[m] = 4 * (L[p] * dL[q] + L[q] * dL[p])
    return d
DN = np.array([dN(*g) for g in GP])            # (4,10,3)
lam, mu = E * nu / ((1 + nu) * (1 - 2 * nu)), E / (2 * (1 + nu))
D = np.array([[lam + 2 * mu, lam, lam, 0, 0, 0], [lam, lam + 2 * mu, lam, 0, 0, 0], [lam, lam, lam + 2 * mu, 0, 0, 0],
              [0, 0, 0, mu, 0, 0], [0, 0, 0, 0, mu, 0], [0, 0, 0, 0, 0, mu]])

dof = (3 * T[:, :, None] + np.arange(3)).reshape(ne, 30)
K = None
CH = 40000
for s in range(0, ne, CH):
    Tc = T[s:s + CH]; m = len(Tc)
    Xe = X[Tc]                                 # (m,10,3)
    Ke = np.zeros((m, 30, 30))
    for g in range(4):
        J = np.einsum("aj,mak->mjk", DN[g], Xe)    # J[j,k] = d x_k / d xi_j  (constant for straight sides)
        detJ = np.linalg.det(J)
        assert (detJ > 0).all()
        G = np.linalg.solve(J, np.broadcast_to(DN[g].T, (m, 3, 10)))   # (m,3,10) = dN/dx
        B = np.zeros((m, 6, 30))
        B[:, 0, 0::3] = G[:, 0]; B[:, 1, 1::3] = G[:, 1]; B[:, 2, 2::3] = G[:, 2]
        B[:, 3, 0::3] = G[:, 1]; B[:, 3, 1::3] = G[:, 0]
        B[:, 4, 0::3] = G[:, 2]; B[:, 4, 2::3] = G[:, 0]
        B[:, 5, 1::3] = G[:, 2]; B[:, 5, 2::3] = G[:, 1]
        Ke += np.einsum("mia,ij,mjb->mab", B, D, B) * (detJ / 24.0)[:, None, None]
    dc = dof[s:s + CH]
    Kc = sp.coo_matrix((Ke.ravel(), (np.repeat(dc, 30, axis=1).ravel(), np.tile(dc, (1, 30)).ravel())),
                       shape=(3 * n, 3 * n)).tocsr()
    K = Kc if K is None else K + Kc
t_asm = time.time() - t0 - t_read

F = np.zeros(3 * n)
for nid, j, v in loads:
    F[3 * pos[nid] + j - 1] += v
fx = np.zeros(3 * n, bool)
fp = pos[np.array(fixed)]
for j in range(3):
    fx[3 * fp + j] = True
free = np.where(~fx)[0]
Kff = K[free][:, free].tocsr()
Ff = F[free]
# rigid-body modes as near-null space
Xf = X.repeat(3, axis=0)[free]; comp = np.tile(np.arange(3), n)[free]
c = X.mean(axis=0)
Bns = np.zeros((len(free), 6))
for j in range(3):
    Bns[comp == j, j] = 1
x, y, z = (Xf - c).T
Bns[comp == 0, 3] = -y[comp == 0]; Bns[comp == 1, 3] = x[comp == 1]
Bns[comp == 1, 4] = -z[comp == 1]; Bns[comp == 2, 4] = y[comp == 2]
Bns[comp == 2, 5] = -x[comp == 2]; Bns[comp == 0, 5] = z[comp == 0]
assert len(free) % 3 == 0 and (comp.reshape(-1, 3) == [0, 1, 2]).all()   # whole nodes fixed -> 3x3 blocks
Kb = Kff.tobsr(blocksize=(3, 3))
ml = pyamg.smoothed_aggregation_solver(Kb, B=Bns, symmetry="symmetric", strength=("symmetric", {"theta": float(__import__("os").environ.get("AMG_THETA", "0.0"))}),
                                       max_levels=20, max_coarse=1500, coarse_solver="splu")
print(f"AMG setup done {time.time()-t0:.0f}s: {ml}", file=sys.stderr, flush=True)
res = []
u_f = ml.solve(Ff, x0=np.zeros_like(Ff), tol=rtol, accel="cg", maxiter=2000, residuals=res,
               callback=lambda xk: (len(res) % 20 == 0) and print(f"  it {len(res)} res {res[-1]/res[0]:.2e} {time.time()-t0:.0f}s", file=sys.stderr, flush=True))
t_sol = time.time() - t0 - t_read - t_asm
u = np.zeros(3 * n); u[free] = u_f
rel_res = np.linalg.norm(Ff - Kff @ u_f) / np.linalg.norm(Ff)
out = {"deck": deck, "nodes": int(n), "elements": int(ne), "dofs_free": int(len(free)),
       "compliance_J": float(F @ u) / 1000.0, "cg_iterations": len(res) - 1, "relative_residual": float(rel_res),
       "reaction_N": ((K @ u - F).reshape(-1, 3)[fp].sum(axis=0)).tolist(),
       "max_disp_mm": float(np.linalg.norm(u.reshape(-1, 3), axis=1).max()),
       "times_s": {"read": round(t_read, 1), "assemble": round(t_asm, 1), "solve": round(t_sol, 1)}}
print(json.dumps(out, indent=1))
