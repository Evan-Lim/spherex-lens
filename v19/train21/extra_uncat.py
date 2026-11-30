"""Website-path detections that sit on an UNCATALOGUED star whose own photometry changed >= 10% at >= 3 sigma
(Track-4 label 'grey_zone', provenance 'uncatalogued_change').  Never used in training (no catalogue -> no label);
written to out/extra_uncat.json for an out-of-fold check: does the model find changes on stars nobody catalogued?"""
import glob, json, os, sys
import numpy as np
sys.argv = ["x"]; import a21_website as A
out = []
for f in sorted(glob.glob("out/a21_*.json")):
    d = json.load(open(f)); patch = d["patch"]
    lab_f, _, _, _ = A.where(patch)
    lab = np.load(lab_f, allow_pickle=True)
    pr, pv, L = lab["pair"].astype(str), lab["provenance"].astype(str), lab["label4"].astype(str)
    ra, dec = lab["ra"].astype(float), lab["dec"].astype(float); fa, sg = lab["fc_A"].astype(float), lab["sig"].astype(float)
    for r in d["rows"]:
        if r["label"] != "unlabelled":
            continue
        m = np.where((pr == r["pair"]) & (pv == "uncatalogued_change"))[0]
        if not len(m):
            continue
        sep = np.hypot((ra[m] - r["ra"]) * np.cos(np.radians(r["dec"])), dec[m] - r["dec"]) * 3600
        j = int(np.argmin(sep))
        if sep[j] < A.MATCH:
            r = dict(r, label="uncat_change", how="track4_uncat", star_uid=f"uncat:{patch}:{ra[m][j]:.5f}:{dec[m][j]:.5f}",
                     fc=float(fa[m][j]), sig=float(sg[m][j]), sep=float(sep[j]))
            out.append(r)
json.dump(out, open("out/extra_uncat.json", "w"))
import collections
print(len(out), "rows;", len({r["star_uid"] for r in out}), "stars;", collections.Counter(r["patch"] for r in out).most_common(10))
