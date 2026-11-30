"""Catalogue-level funnel: every catalogued variable in every used visit pair (detected or not)."""
import glob, os, collections
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
rows = []
for f in sorted(glob.glob(os.path.join(HERE, "startables", "*.npz"))):
    z = np.load(f)
    if not z.files:
        continue
    n = len(z["pair"])
    rows.append({k: z[k] for k in z.files} | {"patch": np.array([os.path.basename(f)[:-4]] * n)})
A = {k: np.concatenate([r[k] for r in rows]) for k in rows[0]}
n = len(A["pair"])
meas = np.isfinite(A["fc_A"]) & (A["n_A"] >= 2)
chg = meas & (np.abs(A["fc_A"]) >= 0.10) & (np.abs(A["sig_A"]) >= 3)
chg_all = np.isfinite(A["fc_all"]) & (np.abs(A["fc_all"]) >= 0.10) & (np.abs(A["sig_all"]) >= 3)
# detected = some realexam7 detection of the same patch+pair was assigned to this star
dset = set()
for f in glob.glob(os.path.join(HERE, "realexam7", "*.npz")):
    z = np.load(f); p = os.path.basename(f)[:-4]
    for pr, sid in zip(z["pair"], z["star_id"]):
        if sid >= 0:
            dset.add((p, str(pr), int(sid)))
det = np.array([(p, str(pr), int(s)) in dset for p, pr, s in zip(A["patch"], A["pair"], A["star"])])
near_det = None
print(f"catalogued-variable x visit-pair rows: {n} ({len(set(zip(A['patch'], A['star'])))} unique stars, {len(set(A['patch']))} patches)")
print(f"  measured (>=2 matched exposure pairs in half A): {meas.sum()}")
print(f"  changed >=10% & >=3 sigma (half A): {chg.sum()}  | pooled halves: {chg_all.sum()}")
print(f"  detected by the pipeline: {det.sum()};  changed AND detected: {(chg & det).sum()};  changed but NOT detected: {(chg & ~det).sum()}")
g = A["gmag"]
for lo, hi in ((0, 15), (15, 17), (17, 19), (19, 30)):
    m = (g >= lo) & (g < hi)
    print(f"  G {lo}-{hi}: rows {m.sum()}, changed {(chg & m).sum()}, detected {(det & m).sum()}, changed&detected {(chg & det & m).sum()}")
nog = ~np.isfinite(g)
print(f"  no Gaia counterpart: rows {nog.sum()}, changed {(chg & nog).sum()}, detected {(det & nog).sum()}")
c = collections.Counter()
for p in A["prov"][chg & det]:
    for t in p.split(","):
        c[t] += 1
print("  provenance of changed&detected:", dict(c))
print("  |fc_A| percentiles of measured catalogued variables (10/50/90):", np.round(np.nanpercentile(np.abs(A["fc_A"][meas]), [10, 50, 90]), 3))
