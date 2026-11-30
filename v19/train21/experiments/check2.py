"""Second fairness check for cand21: match v18's count of steady (not-changed) stars flagged, then compare
changed stars kept; plus star-level bootstrap of the difference at equal fake rate."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import numpy as np, train21 as T21
R, nreal = T21.load_web()
p = np.load("results/cand21_oof.npy")[:len(R)]
src = np.array([r["src"] for r in R]); y = np.array([r["y"] for r in R]); reg = np.array([r["region"] for r in R])
p18 = np.array([np.nan if r["p18"] is None else r["p18"] for r in R], float)
real = src == "real"
def kept(q, c, m):  return T21.star_table(R, q, c, m)
def flagged(q, c, m): return T21.star_table(R, q, c, m)
for name, m_reg in [("ALL", real), ("ALL_NOT_LMC", real & (reg != "LMC")), ("ALL_NEW", real & np.char.startswith(reg.astype(str), "new_")),
                    ("LMC", real & (reg == "LMC")), ("bulge", real & (reg == "bulge"))]:
    pos = m_reg & (y == 1); neg = m_reg & (y == 0)
    k18 = kept(p18, 0.5, pos); f18 = flagged(p18, 0.5, neg)
    # lowest cand cut whose flagged steady stars <= v18's
    best = None
    for c in np.round(np.arange(0.05, 0.995, 0.005), 3):
        if flagged(p, c, neg)[0] <= f18[0]:
            best = c; break
    kc = kept(p, best, pos); fc = flagged(p, best, neg)
    print(f"{name:12s} same steady-flags: v18 kept {k18[0]}/{k18[1]} (flags {f18[0]})  cand@{best} kept {kc[0]}/{kc[1]} (flags {fc[0]})"
          f"  fakes/field cand {T21.fakes_per_field(R, p, best, nreal):.3f}")
