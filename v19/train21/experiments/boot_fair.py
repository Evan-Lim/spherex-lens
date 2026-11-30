"""Paired bootstrap over stars (and fake fields) on v18-unseen patches: v18 @0.5 vs cand @0.27."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import sys, json, numpy as np, train21 as T21, train_v19b as B
TAG = sys.argv[1] if len(sys.argv) > 1 else "cand21"
O = B.old_rows(); SEEN = set(O["group"][O["src"] == "real_old"].tolist())
R, nreal = T21.load_web(); p = np.load(f"results/{TAG}_oof.npy")[:len(R)]
src = np.array([r["src"] for r in R]); y = np.array([r["y"] for r in R]); g = np.array([r["group"] for r in R]).astype(str)
p18 = np.array([np.nan if r["p18"] is None else r["p18"] for r in R], float)
un = (src == "real") & ~np.isin(g, list(SEEN))
def per_star(q, c, m):
    d = {}
    for i in np.where(m)[0]:
        d[R[i]["star"]] = d.get(R[i]["star"], False) or bool(q[i] >= c)
    return d
CUT = json.load(open(f"results/{TAG}_fair.json"))["cand_same_steady_flags"]["cut"]
pos18, posC = per_star(p18, .5, un & (y == 1)), per_star(p, CUT, un & (y == 1))
neg18, negC = per_star(p18, .5, un & (y == 0)), per_star(p, CUT, un & (y == 0))
P = sorted(pos18); N = sorted(neg18)
dp = np.array([posC[s] - pos18[s] for s in P], float); dn = np.array([negC[s] - neg18[s] for s in N], float)
# fakes per field: per-field difference
fields = sorted(nreal)
cat = np.array([r["cat"] for r in R]); area = np.array([r["area"] or 0 for r in R], float)
def ff(q, c):
    m = (src == "fake") & np.isin(cat, list(T21.WEB)) & (q >= c)
    return np.array([area[m & (g == f)].sum() / nreal[f] for f in fields])
df = ff(p, CUT) - ff(p18, .5)
rng = np.random.default_rng(0); B_ = 5000
bp = np.array([dp[rng.integers(0, len(dp), len(dp))].sum() for _ in range(B_)])
bn = np.array([dn[rng.integers(0, len(dn), len(dn))].sum() for _ in range(B_)])
bf = np.array([df[rng.integers(0, len(df), len(df))].mean() for _ in range(B_)])
print(f"changed stars kept, cand - v18: {dp.sum():+.0f}  95% [{np.percentile(bp,2.5):+.0f}, {np.percentile(bp,97.5):+.0f}]  P(cand worse) {np.mean(bp<0):.3f}")
print(f"steady stars flagged, cand - v18: {dn.sum():+.0f}  95% [{np.percentile(bn,2.5):+.0f}, {np.percentile(bn,97.5):+.0f}]  P(cand worse) {np.mean(bn>0):.3f}")
print(f"fakes per field, cand - v18: {df.mean():+.3f}  95% [{np.percentile(bf,2.5):+.3f}, {np.percentile(bf,97.5):+.3f}]  P(cand worse) {np.mean(bf>0):.3f}")
print("stars where they disagree: cand-only kept", int((dp>0).sum()), " v18-only kept", int((dp<0).sum()))
