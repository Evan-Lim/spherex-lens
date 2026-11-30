"""Who are the bulge 'not changed' stars the candidate flags?  Compare flagged vs not flagged, and with other regions."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import numpy as np, json, glob, os, train21 as T21
R, nreal = T21.load_web()
p = np.load("results/cand21_oof.npy")[:len(R)]
raw = []
for f in sorted(glob.glob("out/a21_*.json")):
    for r in json.load(open(f))["rows"]:
        if r["label"] in ("changed_real", "steady", "steady_cat", "catalogued_quiet"):
            raw.append(r)
assert len(raw) == sum(1 for r in R if r["src"] == "real")
C = 0.26
def summ(idx, name):
    if not len(idx): print(name, "none"); return
    a = lambda k: np.array([raw[i].get(k) if raw[i].get(k) is not None else np.nan for i in idx], dtype=object)
    snr = np.array([raw[i]["snr"] for i in idx], float); g = np.array([raw[i]["gmag"] or np.nan for i in idx], float)
    sep = np.array([raw[i]["sep"] or np.nan for i in idx], float)
    lab = [raw[i]["label"] for i in idx]; kind = [raw[i]["kind"] for i in idx]; how = [raw[i]["how"] for i in idx]; st = [raw[i]["stack"] for i in idx]
    from collections import Counter
    print(f"{name:34s} n={len(idx):4d} snr med {np.nanmedian(snr):6.1f} p90 {np.nanpercentile(snr,90):6.1f} | G med {np.nanmedian(g):5.2f} | sep med {np.nanmedian(sep):4.1f}"
          f" | {dict(Counter(lab))} {dict(Counter(kind))} {dict(Counter(how))} {dict(Counter(st))}")
ri = np.where(np.array([r["src"] for r in R]) == "real")[0]
reg = np.array([R[i]["region"] for i in ri]); y = np.array([R[i]["y"] for i in ri]); pp = p[ri]
for rg in ["bulge", "LMC", "new_lpv", "other_old"]:
    m = reg == rg
    summ(np.where(m & (y == 0) & (pp >= C))[0], f"{rg} not-changed FLAGGED")
    summ(np.where(m & (y == 0) & (pp < C))[0], f"{rg} not-changed not flagged")
    summ(np.where(m & (y == 1))[0], f"{rg} changed")
