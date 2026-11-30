"""Print total volume and compliance of CAD solid, reference and voxel model, and the CAD/reference ratios, from results/.
usage: python results_table.py [RESULTS_DIR]   (default results/)"""
import json
import sys
from pathlib import Path

RESULTS = Path(__file__).parent / (sys.argv[1] if len(sys.argv) > 1 else "results")
CASES = {"01_l_bracket": "L-bracket", "02_footbridge": "Footbridge", "03_chair": "Chair", "04_cantilever": "Cantilever"}
MODELS = {"cad": "CAD", "refnd": "Ref.", "voxel": "Voxel"}

print(f"{'Benchmark':12s}" + "".join(f"{'V ' + n + ' (cm3)':>18s}" for n in MODELS.values())
      + "".join(f"{'C ' + n + ' (J)':>16s}" for n in MODELS.values()) + f"{'V CAD/Ref':>11s}{'C CAD/Ref':>11s}")
for case, name in CASES.items():
    r = {m: json.loads((RESULTS / f"{case}_{m}_fine.json").read_text(encoding="utf-8")) for m in MODELS}
    V = {m: r[m]["geom_volume_mm3"] / 1e3 for m in MODELS}           # total volume incl. non-design regions
    C = {m: r[m]["results"]["tight"]["compliance_J"] for m in MODELS}   # C = F^T u
    print(f"{name:12s}" + "".join(f"{V[m]:18,.2f}" for m in MODELS) + "".join(f"{C[m]:16.4e}" for m in MODELS)
          + f"{V['cad'] / V['refnd']:11.3f}{C['cad'] / C['refnd']:11.3f}")
