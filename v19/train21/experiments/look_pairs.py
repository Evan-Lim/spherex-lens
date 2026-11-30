"""Per patch pair: median raw flux change (col6) and ensemble flux ratio (ctx1 ens_alpha_med) over ALL detections."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import numpy as np, json, glob, train21 as T21
names = list(T21.NAMES); i6, i1, i9 = names.index("col6"), names.index("ctx1"), names.index("ctx9")
rows = []
for f in sorted(glob.glob("out/a21_*.json")):
    d = json.load(open(f))
    by = {}
    for r in d["rows"]:
        by.setdefault(r["pair"], []).append(r)
    for pr, rs in by.items():
        F = np.array([T21.vec(r) for r in rs], float)
        nl = sum(r["label"] in ("steady", "steady_cat", "catalogued_quiet") for r in rs)
        rows.append((d["patch"], pr, len(rs), nl, np.nanmedian(F[:, i6]), np.nanmedian(np.abs(F[:, i6])), np.nanmedian(F[:, i1]), np.nanmedian(F[:, i9])))
rows.sort(key=lambda x: -abs(x[4]) if np.isfinite(x[4]) else 0)
print("patch pair n_det n_notchanged  med_frac  med|frac|  ens_alpha_med  ctx9")
for r in rows[:25]:
    print(f"{r[0]:16s} {r[1]:5s} {r[2]:5d} {r[3]:4d}  {r[4]:+.3f}  {r[5]:.3f}  {r[6]:.3f}  {r[7]:.2f}")
a = np.array([abs(r[4]) for r in rows if np.isfinite(r[4])])
print("pairs", len(rows), "with |median frac| > 0.05:", int((a > .05).sum()), " > 0.08:", int((a > .08).sum()))
for P in ("M22", "M4", "Bulge_South", "Lagoon_M8"):
    print(P, [(r[1], round(r[4], 3), round(r[6], 3)) for r in rows if r[0] == P])
