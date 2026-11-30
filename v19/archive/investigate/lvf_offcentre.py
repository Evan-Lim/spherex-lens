"""Wavelength mismatch between the two visits, at the field centre (what step1 matches) and 5' off-centre
(where most stars in a 12' cut-out are).  Per detector, |d ln lambda| between epoch-A and epoch-B exposures."""
import json, glob, os, re, numpy as np, warnings
warnings.filterwarnings("ignore")
from astropy.io.votable import parse_single_table
from spherexlens.ingest import lvf
from spherexlens.eval import harness
out = []
for mf in sorted(glob.glob("data_cache/*_meta.json")):
    m = json.load(open(mf)); t = m["target"]; ra, dec = m["meta"]["ra"], m["meta"]["dec"]
    xml = glob.glob(f"data_cache/sia2_{m['collection']}_{ra:.4f}_{dec:.4f}_*.xml")
    if not xml: print(t, "no sia xml"); continue
    tab = parse_single_table(xml[0]).to_table()
    rows = {}
    r0 = tab[0]; cols = tab.colnames
    cu = next(c for c in cols if str(r0[c]).startswith("https://") and ".fits" in str(r0[c]))
    cs = next(c for c in cols if str(r0[c]).startswith("POLYGON"))
    cb = next(c for c in cols if re.fullmatch(r"SPHEREx-D\d", str(r0[c])))
    for r in tab:
        b = os.path.basename(str(r[cu])).split("?")[0].replace(".fits", "")
        rows[b] = {"s_region": str(r[cs]), "energy_bandpassname": str(r[cb])}
    f = harness.load_field("data_cache", t); ea, eb = harness.deep_pair(f)
    by = {}
    for p, e in zip(m["paths"], m["epochs"]):
        b = os.path.basename(p).replace("_cut.fits", "")
        if b in rows and e in (ea, eb):
            by.setdefault((e, lvf.detector_of(rows[b])), []).append(rows[b])
    cd = np.cos(np.radians(dec)); offs = [(0, 0)] + [(dx / 60 / cd, dy / 60) for dx, dy in ((5, 0), (-5, 0), (0, 5), (0, -5))]
    centre, off, best = [], [], []
    for d in range(1, 7):
        A0, B0 = by.get((ea, d), []), by.get((eb, d), [])
        cands = [abs(np.log(la / lb)) for a in A0 for b in B0
                 if (la := lvf.wavelength_um(a, ra, dec)) and (lb := lvf.wavelength_um(b, ra, dec))]
        if cands: best.append(min(cands))
        A, B = by.get((ea, d), []), by.get((eb, d), [])
        for a in A:
            for b in B:
                for i, (o1, o2) in enumerate(offs):
                    la, lb = lvf.wavelength_um(a, ra + o1, dec + o2), lvf.wavelength_um(b, ra + o1, dec + o2)
                    if la and lb:
                        (centre if i == 0 else off).append(abs(np.log(la / lb)))
    row = dict(field=t, best_pair_centre_max=round(float(max(best)), 4) if best else None,
               n_det_best_over_0012=int(sum(b > 0.012 for b in best)), centre_median=round(float(np.median(centre)), 4) if centre else None,
               off5_median=round(float(np.median(off)), 4) if off else None,
               off5_p90=round(float(np.percentile(off, 90)), 4) if off else None,
               off5_frac_over_0012=round(float(np.mean(np.array(off) > 0.012)), 2) if off else None)
    out.append(row); print(row, flush=True)
json.dump(out, open(r"C:/Users/User/spherex-ml/v19/investigate/lvf_offcentre.json", "w"), indent=1)
