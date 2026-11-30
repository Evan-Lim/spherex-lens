"""Flux calibration for single-exposure injections.
Per detector: solar-analog Gaia stars (0.70 < BP-RP < 0.95, G 11.5-16, isolated) give c_star in
    log10(F_aper) = c_star - 0.4 * V,   V = G + 0.14  (Gaia G-V for BP-RP ~0.82)
and real labelled asteroids (astexam8 y=1, predicted V) give the asteroid/solar-analog ratio R_det (median).
Injected asteroid flux: F = R_det * 10**(c_star - 0.4 V) (aperture r = 2 native px, same as templates).
Writes cache/calib5.json."""
import glob
import json
import math
import os
from collections import defaultdict

import t5
from t5 import np
import phot5


def spec_for(name):
    for d in (os.path.join(t5.HERE, "specs"), os.path.join(t5.T3, "specs2")):
        p = os.path.join(d, name + ".json")
        if os.path.exists(p):
            return json.load(open(p))
    return None


def main():
    star = defaultdict(list); ast = defaultdict(list)
    files = sorted(glob.glob(os.path.join(t5.HERE, "astexam8", "*.npz")))
    for k, f in enumerate(files):
        name = os.path.basename(f)[:-4]
        z = np.load(f)
        s = spec_for(name)
        if s is None:
            continue
        det = int(s["band"][-1])
        exps = {x["epoch"]: x for x in s["exposures"]}
        cuts = {}
        for e, x in exps.items():
            try:
                cuts[e] = phot5.Cut(x["path"])
            except Exception:
                pass
        # stars: every other field is enough
        if k % 2 == 0 and cuts:
            gaia = s["catalogs"]["gaia"]
            g = np.array([q["gmag"] for q in gaia]); bprp = np.array([(q.get("bpmag") or np.nan) - (q.get("rpmag") or np.nan) for q in gaia], float)
            ra = np.array([q["ra"] for q in gaia]); de = np.array([q["dec"] for q in gaia])
            sel = np.where((g > 11.5) & (g < 16) & (bprp > 0.7) & (bprp < 0.95))[0][:40]
            c = math.cos(math.radians(s["dec"]))
            for j in sel:
                d = np.hypot(((ra - ra[j] + 180) % 360 - 180) * c, de - de[j]) * 3600
                if ((d < 20) & (d > 0.01) & (g < g[j] + 3)).any():
                    continue
                cu = cuts[list(cuts)[0]]
                x, y = cu.pix(ra[j], de[j])
                fl, er, _, ok = cu.aper(x[0], y[0])
                if ok and fl > 0 and fl / er > 5:
                    star[det].append(math.log10(fl) + 0.4 * (g[j] + 0.14))
        for i in np.where(z["y"] == 1)[0]:
            e = int(z["ast_epoch"][i])
            if e not in cuts or not np.isfinite(z["vmag"][i]):
                continue
            x, y = cuts[e].pix(z["ra"][i], z["dec"][i])
            fl, er, _, ok = cuts[e].aper(x[0], y[0])
            if ok and fl > 0:
                ast[det].append((float(z["vmag"][i]), math.log10(fl) + 0.4 * float(z["vmag"][i]), fl / er))
    out = {}
    for det in range(1, 7):
        cs = float(np.median(star[det])) if star[det] else None
        a = np.array(ast[det]) if ast[det] else np.zeros((0, 3))
        ra_ = (a[:, 1] - cs) if (len(a) and cs is not None) else np.zeros(0)
        out[det] = {"c_star": cs, "n_star": len(star[det]), "c_star_mad": float(np.median(np.abs(np.array(star[det]) - cs))) if star[det] else None,
                    "n_ast": int(len(a)), "log_ratio_med": float(np.median(ra_)) if len(ra_) else None,
                    "log_ratio_mad": float(np.median(np.abs(ra_ - np.median(ra_)))) if len(ra_) else None,
                    "ast_snr_med": float(np.median(a[:, 2])) if len(a) else None}
        print(det, out[det], flush=True)
    t5.jdump(out, os.path.join(t5.CACHE, "calib5.json"))


if __name__ == "__main__":
    main()
