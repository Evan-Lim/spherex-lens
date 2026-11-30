"""Did the globular-cluster fields help?  Held-out (out-of-fold) steady-star flags on the old cluster patches M22 / M4 / M55
and on the new GC fields, cand21 vs a new tag, each at its own fair cut (results/<tag>_fair.json).
cand21's predictions cover the rows without GC fields (same order, GC files left out)."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import sys, json, numpy as np, train21 as T21
NEW = sys.argv[1] if len(sys.argv) > 1 else "cand22"
R, nreal = T21.load_web()
src = np.array([r["src"] for r in R]); g = np.array([r["group"] for r in R]).astype(str); y = np.array([r["y"] for r in R])
p18 = np.array([np.nan if r["p18"] is None else r["p18"] for r in R], float)
no_gc = ~np.char.startswith(g, "GC_")
p_old = np.full(len(R), np.nan); p_old[no_gc] = np.load("results/cand21_oof.npy")[:no_gc.sum()]
p_new = np.load(f"results/{NEW}_oof.npy")[:len(R)]
cut = {t: json.load(open(f"results/{t}_fair.json"))["cand_same_steady_flags"]["cut"] for t in ("cand21", NEW)}
print("cuts", cut)
for name, m in [("M22", g == "M22"), ("M4", g == "M4"), ("M55", g == "M55"), ("new GC fields", np.char.startswith(g, "GC_"))]:
    m = m & (src == "real")
    out = []
    for lab, q, c in (("v18*", p18, .5), ("cand21", p_old, cut["cand21"]), (NEW, p_new, cut[NEW])):
        if np.all(np.isnan(q[m])):
            out.append(f"{lab} -"); continue
        k = T21.star_table(R, np.nan_to_num(q, nan=-1), c, m & (y == 1)); f = T21.star_table(R, np.nan_to_num(q, nan=-1), c, m & (y == 0))
        out.append(f"{lab} changed {k[0]}/{k[1]} steady-flagged {f[0]}/{f[1]}")
    print(f"{name:14s} " + " | ".join(out))
print("(* v18 trained on M22/M4/M55 -> in-sample there)")
