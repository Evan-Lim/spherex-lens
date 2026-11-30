import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import numpy as np, json, glob, collections, train21 as T21
R, nreal = T21.load_web()
p = np.load("results/cand21_oof.npy")[:len(R)]
raw = [r for f in sorted(glob.glob("out/a21_*.json")) for r in json.load(open(f))["rows"]
       if r["label"] in ("changed_real", "steady", "steady_cat", "catalogued_quiet")]
ri = np.where(np.array([r["src"] for r in R]) == "real")[0]; pp = p[ri]
idx = [k for k, r in enumerate(raw) if T21.region(r["patch"]) == "bulge"]
fl = collections.Counter(); tot = collections.Counter(); ch = collections.Counter()
for k in idx:
    r = raw[k]; key = (r["patch"], r["pair"])
    tot[key] += 1
    if r["label"] == "changed_real": ch[key] += 1
    elif pp[k] >= 0.26: fl[key] += 1
print("patch pair  flagged-not-changed / rows / changed")
for key, n in fl.most_common(15):
    print(key, n, tot[key], ch[key])
# feature view: names used
names = list(T21.NAMES)
F = np.array([R[i]["x"] for i in ri], float)
def show(mask, lab):
    print(lab, {n: round(float(np.nanmedian(F[mask, names.index(n)])), 3) for n in
                ("snr", "col6", "col7", "col8", "d_psf_corr", "ctx9", "bright_star_gmag", "masked_frac", "e1_dlnlam_max", "s_red", "s_blue", "fwhm_ratio")})
reg = np.array([T21.region(r["patch"]) for r in raw]); lab = np.array([r["label"] for r in raw])
nc = lab != "changed_real"
show((reg == "bulge") & nc & (pp >= .26), "bulge FLAG")
show((reg == "bulge") & nc & (pp < .26), "bulge ok  ")
show((reg == "bulge") & ~nc, "bulge CHG ")
show((reg == "new_lpv") & ~nc, "lpv   CHG ")
