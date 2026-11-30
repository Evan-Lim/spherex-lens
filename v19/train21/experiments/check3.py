"""cand21 at ONE cut (0.26) vs v18 at 0.5, every region: changed stars kept, steady stars flagged, fakes per field."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import numpy as np, train21 as T21
R, nreal = T21.load_web()
p = np.load("results/cand21_oof.npy")[:len(R)]
src = np.array([r["src"] for r in R]); y = np.array([r["y"] for r in R]); reg = np.array([r["region"] for r in R]).astype(str)
p18 = np.array([np.nan if r["p18"] is None else r["p18"] for r in R], float)
real = src == "real"; C = 0.26
print("fakes/field  v18", round(T21.fakes_per_field(R, p18, 0.5, nreal), 3), " cand", round(T21.fakes_per_field(R, p, C, nreal), 3))
for name in ["LMC", "SMC", "bulge", "other_old", "new_lpv", "new_yso", "new_blazar", "new_nep", "ALL_NOT_LMC", "ALL_NEW", "ALL"]:
    m = real & ({"ALL": np.ones(len(R), bool), "ALL_NOT_LMC": reg != "LMC", "ALL_NEW": np.char.startswith(reg, "new_")}.get(name, reg == name))
    a = [T21.star_table(R, q, c, m & (y == 1)) for q, c in ((p18, .5), (p, C))]
    b = [T21.star_table(R, q, c, m & (y == 0)) for q, c in ((p18, .5), (p, C))]
    print(f"{name:12s} changed kept  v18 {a[0][0]:3d}/{a[0][1]:<3d} cand {a[1][0]:3d}/{a[1][1]:<3d} | steady flagged v18 {b[0][0]:3d}/{b[0][1]:<4d} cand {b[1][0]:3d}/{b[1][1]}")
