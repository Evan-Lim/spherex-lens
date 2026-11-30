"""Full comparison v18 / cand21 / cand22 on identical rows.
View A: rows WITHOUT the GC fields (all three models scored them; cand21/cand22 out-of-fold).
View B: all rows incl. GC fields (v18 vs cand22 only; cand21 never saw/scored GC fields).
Cuts per model: "same fakes"  = lowest cut with fakes/field <= v18's at 0.5;
                "same steady" = lowest cut whose steady flags on v18-UNSEEN rows of the view <= v18's.
Regions marked * are patches v18 was trained on (its numbers there are in-sample)."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import json, numpy as np, train21 as T21, train_v19b as B
from sklearn.metrics import roc_auc_score
O = B.old_rows(); SEEN = set(O["group"][O["src"] == "real_old"].tolist())
R, nreal = T21.load_web()
src = np.array([r["src"] for r in R]); y = np.array([r["y"] for r in R]); g = np.array([r["group"] for r in R]).astype(str)
reg = np.array([r["region"] for r in R]).astype(str); stk = np.array([r["stack"] for r in R]).astype(str)
real = src == "real"; isgc = np.char.startswith(g, "GC_"); unseen = real & ~np.isin(g, list(SEEN))
P = {"v18": np.array([np.nan if r["p18"] is None else r["p18"] for r in R], float)}
P["cand21"] = np.full(len(R), np.nan); P["cand21"][~isgc] = np.load("results/cand21_oof.npy")[:(~isgc).sum()]
P["cand22"] = np.load("results/cand22_oof.npy")[:len(R)]
CUTS = np.round(np.arange(0.05, .995, .005), 3)
def st(q, c, m): return T21.star_table(R, np.nan_to_num(q, nan=-1), c, m)
def fpf(q, c): return T21.fakes_per_field(R, np.nan_to_num(q, nan=-1), c, nreal)
def auc(q, m):
    m = m & np.isfinite(q)
    return round(float(roc_auc_score(y[m], q[m])), 3) if m.sum() and len(set(y[m])) == 2 else None
out = {}
for view, vm, models in (("A_no_gc", real & ~isgc, ("v18", "cand21", "cand22")), ("B_with_gc", real, ("v18", "cand22"))):
    un = vm & unseen
    f18 = fpf(P["v18"], .5); s18 = st(P["v18"], .5, un & (y == 0))[0]
    cuts = {}
    for k in models:
        if k == "v18":
            cuts[k] = {"same_fakes": .5, "same_steady": .5}; continue
        cf = next(c for c in CUTS if fpf(P[k], c) <= f18 + 1e-9)
        cs = next(c for c in CUTS if st(P[k], c, un & (y == 0))[0] <= s18)
        cuts[k] = {"same_fakes": float(cf), "same_steady": float(cs)}
    V = {"cuts": cuts, "rows": {}}
    groups = [("FAIR: all v18-unseen", un)] + [(f"  unseen {r}", un & (reg == r)) for r in sorted(set(reg[un]))] + \
             [("ALL rows", vm), ("ALL not LMC", vm & (reg != "LMC"))] + \
             [(f"* {r}", vm & (reg == r) & np.isin(g, list(SEEN))) for r in ("LMC", "SMC", "bulge", "other_old")] + \
             [("* M22", vm & (g == "M22")), ("* M4", vm & (g == "M4")), ("* M55", vm & (g == "M55"))]
    for name, m in groups:
        row = {"n_changed": st(P["v18"], .5, m & (y == 1))[1], "n_steady": st(P["v18"], .5, m & (y == 0))[1]}
        for k in models:
            for cn in ("same_fakes", "same_steady"):
                c = cuts[k][cn]
                row[f"{k}|{cn}"] = (st(P[k], c, m & (y == 1))[0], st(P[k], c, m & (y == 0))[0])
            row[f"{k}|auc"] = auc(P[k], m)
        V["rows"][name] = row
    V["fakes_per_field"] = {k: {cn: round(fpf(P[k], c), 3) for cn, c in cuts[k].items()} for k in models}
    nc = vm & (y == 0)
    V["lmc_shortcut_auc"] = {k: round(float(roc_auc_score((reg[nc] == "LMC").astype(int), np.nan_to_num(P[k][nc]))), 3) for k in models}
    for s in ("blue", "red"):
        m = vm & (y == 1) & (stk == s)
        V[f"changed_only_in_{s}"] = {k: "%d/%d" % st(P[k], cuts[k]["same_steady"], m) for k in models}
    out[view] = V
json.dump(out, open("results/compare3.json", "w"), indent=1, default=str)
for view, V in out.items():
    models = list(V["cuts"])
    print(f"\n===== {view}   cuts {V['cuts']}")
    print("fakes/field", V["fakes_per_field"]); print("LMC shortcut AUC", V["lmc_shortcut_auc"])
    print("changed only in blue", V["changed_only_in_blue"], " only in red", V["changed_only_in_red"])
    for cn in ("same_steady", "same_fakes"):
        print(f"--- at {cn}: changed kept / steady flagged")
        for name, row in V["rows"].items():
            print(f"{name:26s} ({row['n_changed']:3d} ch, {row['n_steady']:4d} st)  " +
                  "  ".join(f"{k}: {row[k+'|'+cn][0]:3d} / {row[k+'|'+cn][1]:3d}" for k in models))
    print("--- AUC")
    for name, row in V["rows"].items():
        print(f"{name:26s} " + "  ".join(f"{k} {row[k+'|auc']}" for k in models))
