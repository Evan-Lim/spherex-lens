"""Per-field image-quality numbers vs injection recall: S-map noise calibration, PSF width, exposures."""
import re, sys, json, numpy as np
sys.path.insert(0, r"C:/Users/User/spherex-lens")
from spherexlens.eval import harness
rec = {}
for l in open(r"C:/Users/User/spherex-lens/logs/eval_fixed_20261125.log"):
    m = re.match(r"eval: ([^:]+): .*injection recall ([0-9.]+)", l)
    if m: rec[m.group(1)] = float(m.group(2))
out = []
for t in sorted(rec):
    f = harness.load_field("data_cache", t); ea, eb = harness.deep_pair(f)
    ctx = harness.run_pair(f, ea, eb)
    S = ctx["S"]; v = np.isfinite(S) & (S != 0)
    s = S[v]; mad = 1.4826 * np.median(np.abs(s - np.median(s)))
    frac6 = float(np.mean(np.abs(s) > 6))
    psf = ctx["psf"] or {}; st = psf.get("stamps") or {}
    fw = {str(k): round(harness.psf_moments(v)[1], 2) for k, v in st.items()}
    validfrac = float(v.mean())
    row = dict(field=t, recall=rec[t], S_mad=round(float(mad), 3), S_std=round(float(np.std(s)), 3),
               frac_gt6=round(frac6 * 1e4, 2), valid_frac=round(validfrac, 3),
               psf_model=psf.get("model"), fwhm_px=round(float(psf.get("fwhm_px", np.nan)), 2), fwhm_by_epoch=fw,
               n_exp=ctx["n_exposures"], n_det=len(ctx["detections"]))
    out.append(row); print(row, flush=True)
r = np.array([o["recall"] for o in out])
for k in ("S_mad", "S_std", "valid_frac"):
    x = np.array([o[k] for o in out]); print(k, "corr with recall", round(float(np.corrcoef(x, r)[0, 1]), 2))
json.dump(out, open(r"C:/Users/User/spherex-ml/v19/investigate/fieldquality.json", "w"), indent=1)
