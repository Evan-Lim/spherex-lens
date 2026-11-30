"""Null test compares the two exposures of one (epoch, detector) slot. Their wavelength difference at the
centre and 5' off, vs the field's null false-alarm rate and its 'static changed' fake count."""
import json, glob, os, re, collections, numpy as np, warnings
warnings.filterwarnings("ignore")
from astropy.io.votable import parse_single_table
from spherexlens.ingest import lvf
M = json.load(open("eval/metrics.json"))["null_test"]["per_field"]
rows_null = json.load(open(r"C:/Users/User/spherex-ml/v19/investigate/ml_filter_null_s6.json"))
ksc = collections.Counter(r["field"] for r in rows_null if r["cat"] == "KNOWN_STATIC_CHANGED")
out = []
for mf in sorted(glob.glob("data_cache/*_meta.json")):
    m = json.load(open(mf)); t = m["target"]; ra, dec = m["meta"]["ra"], m["meta"]["dec"]
    tab = parse_single_table(glob.glob(f"data_cache/sia2_{m['collection']}_{ra:.4f}_{dec:.4f}_*.xml")[0]).to_table()
    r0 = tab[0]; cols = tab.colnames
    cu = next(c for c in cols if str(r0[c]).startswith("https://") and ".fits" in str(r0[c]))
    cs = next(c for c in cols if str(r0[c]).startswith("POLYGON"))
    cb = next(c for c in cols if re.fullmatch(r"SPHEREx-D\d", str(r0[c])))
    rows = {os.path.basename(str(r[cu])).split("?")[0].replace(".fits", ""): {"s_region": str(r[cs]), "energy_bandpassname": str(r[cb])} for r in tab}
    slot = collections.defaultdict(list)
    for p, e in zip(m["paths"], m["epochs"]):
        b = os.path.basename(p).replace("_cut.fits", "")
        if b in rows: slot[(e, lvf.detector_of(rows[b]))].append(rows[b])
    cd = np.cos(np.radians(dec)); d = []
    for k, rs in slot.items():
        if len(rs) < 2: continue
        for dx, dy in ((0, 0), (5, 0), (-5, 0), (0, 5), (0, -5)):
            la, lb = (lvf.wavelength_um(r, ra + dx / 60 / cd, dec + dy / 60) for r in rs[:2])
            if la and lb: d.append(abs(np.log(la / lb)))
    pf = M.get(t) or {}
    out.append(dict(field=t, intra_slot_med=round(float(np.median(d)), 4) if d else None,
                    null_fa=pf.get("false_alarms_per_field"), ksc=ksc.get(t, 0), n_real=pf.get("n_realisations")))
for o in out: print(o)
x = np.array([o["intra_slot_med"] for o in out if o["intra_slot_med"] is not None and o["null_fa"]])
y = np.array([o["null_fa"] for o in out if o["intra_slot_med"] is not None and o["null_fa"]])
k = np.array([o["ksc"] / max(o["n_real"] or 1, 1) for o in out if o["intra_slot_med"] is not None and o["null_fa"]])
from scipy.stats import spearmanr
print("spearman intra-slot mismatch vs null FA/field:", spearmanr(x, y))
print("spearman intra-slot mismatch vs static-changed fakes per realisation:", spearmanr(x, k))
json.dump(out, open(r"C:/Users/User/spherex-ml/v19/investigate/lvf_null.json", "w"), indent=1)
