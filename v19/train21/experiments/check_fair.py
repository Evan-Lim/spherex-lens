"""Fair comparison: only patches v18 never saw as real training rows (new v19 fields + old patches outside v18's real_old set).
Candidate cut chosen so that its steady-star flags on these rows <= v18's (and fakes per field reported)."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import sys, json, numpy as np, train21 as T21, train_v19b as B
TAG = sys.argv[1] if len(sys.argv) > 1 else "cand21"
O = B.old_rows(); V18_SEEN = set(O["group"][O["src"] == "real_old"].tolist())
R, nreal = T21.load_web()
p = np.load(f"results/{TAG}_oof.npy")[:len(R)]
src = np.array([r["src"] for r in R]); y = np.array([r["y"] for r in R]); g = np.array([r["group"] for r in R]).astype(str)
reg = np.array([r["region"] for r in R]).astype(str)
p18 = np.array([np.nan if r["p18"] is None else r["p18"] for r in R], float)
unseen = (src == "real") & ~np.isin(g, list(V18_SEEN))
print("v18 trained on", len(V18_SEEN), "patches; unseen patches:", sorted(set(g[unseen])).__len__(),
      "old ones:", sorted(p for p in set(g[unseen]) if not p.startswith(("LPV_", "YSO_", "BLZ_", "NEP_"))))
pos, neg = unseen & (y == 1), unseen & (y == 0)
k18, f18 = T21.star_table(R, p18, .5, pos), T21.star_table(R, p18, .5, neg)
res = {"v18_seen": sorted(V18_SEEN), "v18": dict(kept=k18, flagged=f18, fakes=T21.fakes_per_field(R, p18, .5, nreal))}
for c in np.round(np.arange(0.05, .995, .005), 3):
    if T21.star_table(R, p, c, neg)[0] <= f18[0]:
        break
res["cand_same_steady_flags"] = dict(cut=float(c), kept=T21.star_table(R, p, c, pos), flagged=T21.star_table(R, p, c, neg),
                                     fakes=T21.fakes_per_field(R, p, c, nreal))
c2 = T21.cut_for(R, p, res["v18"]["fakes"], nreal)
res["cand_same_fakes"] = dict(cut=c2, kept=T21.star_table(R, p, c2, pos), flagged=T21.star_table(R, p, c2, neg),
                              fakes=T21.fakes_per_field(R, p, c2, nreal))
for k in ("v18", "cand_same_steady_flags", "cand_same_fakes"):
    print(k, res[k])
# per region on unseen rows at the same-steady-flags cut
for rg in sorted(set(reg[unseen])):
    m = unseen & (reg == rg)
    a = [T21.star_table(R, q, cc, m & (y == 1)) for q, cc in ((p18, .5), (p, c))]
    b = [T21.star_table(R, q, cc, m & (y == 0)) for q, cc in ((p18, .5), (p, c))]
    print(f"  {rg:12s} changed v18 {a[0]} cand {a[1]} | steady flagged v18 {b[0]} cand {b[1]}")
from sklearn.metrics import roc_auc_score
m = unseen
print("AUC unseen rows  v18", round(roc_auc_score(y[m], np.nan_to_num(p18[m])), 3), " cand", round(roc_auc_score(y[m], p[m]), 3))
json.dump(res, open(f"results/{TAG}_fair.json", "w"), indent=1, default=str)
