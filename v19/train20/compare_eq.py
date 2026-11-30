"""Compare models at equal website-mode fake rates (real stars kept, planted kept)."""
import sys, numpy as np
import train_v19 as T
RR, nreal = T.load(); nr = sum(nreal.values())
src = np.array([r["src"] for r in RR]); cat = np.array([r["cat"] for r in RR]); area = np.array([r["area"] or 0 for r in RR], float)
star = np.array([r["star"] for r in RR]); lab = np.array([r["label"] for r in RR])
fake = (src == "fake") & np.isin(cat, list(T.WEB)); rc = (src == "real") & (lab == "changed_real")
st = (src == "real") & np.isin(lab, ["steady", "catalogued_quiet"])
def at(q, target):
    for c in np.linspace(0.01, 0.99, 197):
        if area[fake & (q >= c)].sum() / nr <= target:
            ks = len({s for s in np.unique(star[rc]) if (q[rc & (star == s)] >= c).any()})
            return f"cut {c:.2f}: real rows {int((q[rc] >= c).sum())}/{int(rc.sum())} stars {ks}/{len(np.unique(star[rc]))} steady+quiet flagged {int((q[st] >= c).sum())}/{int(st.sum())} planted {(q[src == 'planted'] >= c).mean():.3f}"
p18 = np.array([np.nan if r["p18"] is None else r["p18"] for r in RR])
for tag in ["v18"] + sys.argv[1:]:
    q = p18 if tag == "v18" else np.load(f"results/{tag}_oof.npy")[-len(RR):]
    print(tag); [print(f"  fakes<={t}: {at(q, t)}") for t in (0.05, 0.2, 0.5, 1.0)]
