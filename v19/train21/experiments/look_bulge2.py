"""For real 'not changed' rows: the label table's measured change |fc_A|, its significance and error, flagged vs not."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import numpy as np, json, glob, os, sys, train21 as T21
sys.argv = ["x"]; import a21_website as A
R, nreal = T21.load_web()
p = np.load("results/cand21_oof.npy")[:len(R)]
raw = [r for f in sorted(glob.glob("out/a21_*.json")) for r in json.load(open(f))["rows"]
       if r["label"] in ("changed_real", "steady", "steady_cat", "catalogued_quiet")]
ri = np.where(np.array([r["src"] for r in R]) == "real")[0]; pp = p[ri]
cache = {}
def lab_for(patch):
    if patch not in cache:
        lab_f, stt_f, _, _ = A.where(patch)
        cache[patch] = (np.load(lab_f, allow_pickle=True), np.load(stt_f, allow_pickle=True) if os.path.exists(stt_f) else None)
    return cache[patch]
out = []
for k, r in enumerate(raw):
    if T21.region(r["patch"]) not in ("bulge", "LMC", "new_lpv", "other_old") or r["label"] == "changed_real":
        continue
    lab, stt = lab_for(r["patch"])
    T, Ts = A.label_tables(lab, stt, r["pair"])
    TT = T if r["how"] == "track4_row" else Ts
    j, s = A.nearest(TT, r["ra"], r["dec"], 6.0)
    fc = TT["fc"][j] if j >= 0 else np.nan
    # significance from the label npz rows (track4) of the same pair
    sig = np.nan
    if r["how"] == "track4_row":
        m = lab["pair"].astype(str) == r["pair"]; sig = lab["sig"].astype(float)[m][j]
    out.append((T21.region(r["patch"]), r["label"], pp[k] >= 0.26, abs(fc), abs(sig), r["snr"], r["gmag"] or np.nan, r["vclass"]))
import collections
for rg in ("bulge", "LMC", "new_lpv", "other_old"):
    for fl in (True, False):
        o = [x for x in out if x[0] == rg and x[2] == fl]
        if not o: continue
        fc = np.array([x[3] for x in o]); sg = np.array([x[4] for x in o])
        print(f"{rg:10s} {'FLAGGED' if fl else 'ok     '} n={len(o):4d} |change| med {np.nanmedian(fc)*100:4.1f}%  >5%: {np.mean(fc>0.05)*100:3.0f}%"
              f"  sig med {np.nanmedian(sg):4.2f}  vclass {dict(collections.Counter(x[7] for x in o).most_common(4))}")
json.dump([list(map(lambda v: v if not isinstance(v, (np.floating, np.bool_)) else v.item(), x)) for x in out], open("results/notchanged_check.json", "w"))
