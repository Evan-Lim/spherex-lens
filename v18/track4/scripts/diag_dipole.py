"""Diagnose changed-but-undetected catalogued stars with |S|>=thr at the star: where did the detection go?
For given patch/pair, re-run the matched co-add + ZOGY (same code) and list raw detections (kind, both lobes) near each star."""
import sys, os, json
import numpy as np
sys.argv, args = sys.argv[:1], sys.argv[1:]
import build4 as B4
B = B4.B
patch, pair = args[0], args[1]
va, vb = [int(x) for x in pair.split("-")]
J, ex = B4.load_meta(patch)
from astropy.io import fits
from astropy.wcs import WCS
for e in ex:
    with fits.open(e["path"]) as h:
        w = WCS(h["IMAGE"].header)
    e["lc"] = float(B.lnlam_at(e, w, [J["ra"]], [J["dec"]])[0][0])
st = np.load(os.path.join(B4.STT, f"{patch}.npz"))
m = (st["pair"] == pair) & np.isfinite(st["fc_A"]) & (st["n_A"] >= 2) & (np.abs(st["fc_A"]) >= 0.1) & (np.abs(st["sig_A"]) >= 3)
nvis = 1 + max(e["visit"] for e in ex)
from step2_coadd import make_target_wcs
import config
field = dict(target=patch, meta={"meta": {"ra": J["ra"], "dec": J["dec"]}}, ra=J["ra"], dec=J["dec"], npix=int(config.NPIX),
             pixscale=float(config.PIXSCALE_ARCSEC), wcs=make_target_wcs(J["ra"], J["dec"], npix=int(config.NPIX)), catalogs={}, exposures=[],
             epoch_mjd={v: float(np.mean([e["mjd"] for e in ex if e["visit"] == v])) for v in range(nvis)})
groups, nm = B.matched_groups(ex, va, vb, J["ra"], J["dec"])
ctx = B.detect_pair(field, groups, va, vb)
w = ctx["wcs"]; S = ctx["S"]
out = []
for i in np.where(m)[0]:
    x, y = w.world_to_pixel_values(st["ra"][i], st["dec"][i])
    near = []
    for d in ctx["detections"]:
        for lobe in ("pos_plus", "pos_minus", "position", "pos"):
            p = d.get(lobe)
            if p is None:
                continue
            r = np.hypot(p[1] - x, p[0] - y) * 3.0
            if r < 12:
                near.append((d.get("kind"), lobe, round(float(r), 1), round(float(d.get("snr") or np.nan), 1),
                             round(float(np.hypot(*(np.subtract(d["pos_plus"], d["pos_minus"])))) * 3, 1) if d.get("pos_plus") is not None and d.get("pos_minus") is not None else None))
    pos = B.harness.detection_position
    out.append(dict(star=int(st["star"][i]), g=float(st["gmag"][i]), fc=float(st["fc_A"][i]), S=float(st["S_at_star"][i]), detected=int(st["detected"][i]),
                    nearest=float(st["nearest_det_arcsec"][i]), raw_near=near))
for o in out:
    print(o)
print("--- NaN check")
from scipy.ndimage import maximum_filter
pk = (S == maximum_filter(S, size=5))
print("S nan frac", float(np.isnan(S).mean()))
for i in np.where(m)[0]:
    x, y = w.world_to_pixel_values(st["ra"][i], st["dec"][i]); xi, yi = int(round(float(x))), int(round(float(y)))
    box = S[yi - 2:yi + 3, xi - 2:xi + 3]
    if not np.isfinite(box).any():
        continue
    j = np.unravel_index(np.nanargmax(np.abs(box)), box.shape); Y, X = yi - 2 + j[0], xi - 2 + j[1]
    win = S[Y - 2:Y + 3, X - 2:X + 3]
    print(int(st["star"][i]), "Smax", round(float(S[Y, X]), 1), "nan_in_5x5_of_peak", int(np.isnan(win).sum()), "is_local_max", bool(pk[Y, X]), "det", int(st["detected"][i]))
