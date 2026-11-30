"""Call stiff.py for every benchmark and model (fine mesh, tight support/load rule).
usage: python driver.py MODELS(voxel,refnd,cad) OUTDIR NWORKERS   e.g. python driver.py voxel,refnd,cad results_new 2
Jobs whose OUTDIR/<case>_<model>_fine.json exists are skipped (results/ holds the published results, so use a new OUTDIR);
one log per job in OUTDIR/logs."""
import os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
here = Path(__file__).parent
PY = sys.executable  # interpreter with gmsh, trimesh and pyamg
cases = ["01_l_bracket", "02_footbridge", "03_chair", "04_cantilever"]
jobs = [(c, m, "fine") for m in sys.argv[1].split(",") for c in cases]
OUT = here / sys.argv[2]
NW = int(sys.argv[3])
(OUT / "logs").mkdir(parents=True, exist_ok=True)
env = dict(os.environ, RULES="tight")
# discrete (STL) models: curvature 4 and minimum element size 0.5 h; the chair and cantilever references fail
# at 0.5 h with a gmsh "overlapping facets" error and use 0.6 h and 0.4 h (the CAD solid has no minimum size)
MIN_FRAC = {("03_chair", "refnd"): "0.6", ("04_cantilever", "refnd"): "0.4"}


def solve(j):
    c, m, lv = j
    if (OUT / f"{c}_{m}_{lv}.json").is_file():
        return j, 0, 0.0
    t = time.time()
    with open(OUT / f"logs/{c}_{m}_{lv}.log", "w") as f:
        stl = {"CURV_OVERRIDE": "4", "MESH_MIN_FRAC": MIN_FRAC.get((c, m), "0.5")} if m in ("refnd", "voxel") else {}
        p = subprocess.Popen([PY, str(here / "stiff.py"), c, m, lv, str(OUT)], stdout=f, stderr=subprocess.STDOUT,
                             env=dict(env, **stl))
        try:
            p.wait(timeout=1500)
        except subprocess.TimeoutExpired:                  # gmsh can hang on a bad surface: kill the job tree
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
            p.wait()
    print(f"{time.strftime('%H:%M:%S')} done {c} {m} {lv} rc={p.returncode} {time.time()-t:.0f}s", flush=True)
    return j, p.returncode, time.time() - t


with ThreadPoolExecutor(NW) as ex:
    list(ex.map(solve, jobs))
print("all done", flush=True)
