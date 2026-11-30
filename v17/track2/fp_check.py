"""False-positive check of the photometric 'changed' rule: same rule on ordinary (non-variable) stars."""
import sys, json, os, numpy as np
import build_patch as B
from astropy.io import fits
from astropy.wcs import WCS
MODE = os.environ.get('MODE', 'binned')
out = {}
for patch in sys.argv[1:]:
    J, ex = B.load_meta(patch); ra0, dec0 = J["ra"], J["dec"]
    cat = json.load(open(os.path.join(B.HERE, "catalogs", f"{patch}.json")))
    st = B.star_list(cat, ra0, dec0, 0.075)
    F, E, L = B.photometry(ex, st["ra"], st["dec"])
    nv = 1 + max(e["visit"] for e in ex)
    vidx = {v: [k for k, e in enumerate(ex) if e["visit"] == v] for v in range(nv)}
    c0 = np.cos(np.radians(dec0)); dx = (((st["ra"] - ra0 + 180) % 360) - 180) * c0 * 60; dy = (st["dec"] - dec0) * 60
    for va in range(nv):
        for vb in range(va + 1, nv):
            ia, ib = vidx[va], vidx[vb]
            if min(len(ia), len(ib)) < B.MIN_VISIT: continue
            res = B.pair_ratio(F, E, L, ex, ia, ib)
            lr = np.log(res["all"][0]); fA = np.nanmedian(F[:, ia], 1); eA = np.nanmedian(E[:, ia], 1)
            ens = (~st["near_var"]) & (st["gmag"] < 18) & (st["dom"] >= 0.5) & (res["all"][1] >= 3) & (fA / eA > 20) & ~(st["ruwe"] > 1.4)
            model, zn = B.zp_model(lr, st["bprp"], dx, dy, ens)
            if model is None: continue
            fc = np.exp(np.log(res["A"][0]) - model(st["bprp"], dx, dy)) - 1
            ordinary = (~st["near_var"]) & (~st["is_var"]) & (res["all"][1] >= 2)
            gflux = np.where(np.isfinite(st["gmag"]), 10 ** (-0.4 * (st["gmag"] - 15)), np.nan); sc = B.noise_model(fc, res["A"][2], gflux, ordinary & (fA / eA > 3), st["dom"])
            okE = np.where(ens & np.isfinite(fc))[0]
            sys_ = max(0.01, 1.4826*np.median(np.abs(fc[okE]-np.median(fc[okE])))) if len(okE) >= 10 else 0.03
            if MODE == "own":
                sc = np.sqrt(res["A"][2]**2 + sys_**2)
            sig = fc / sc; meas = np.isfinite(fc) & (res["A"][1] >= (4 if MODE == "own" else 2)) & np.isfinite(sc)
            chg = meas & (np.abs(fc) >= 0.10) & (np.abs(sig) >= 3)
            ordn = ~st["is_var"] & ~st["near_var"]
            for lo, hi in ((0, 15), (15, 17), (17, 18), (18, 19.5)):
                g = (st["gmag"] >= lo) & (st["gmag"] < hi)
                for nm, m in (("ordinary", ordn), ("ord_iso", ordn & (np.nan_to_num(st["dom"]) >= 0.5)), ("catvar", st["is_var"]), ("catvar_iso", st["is_var"] & (np.nan_to_num(st["dom"]) >= 0.5))):
                    k = (patch, f"{va}-{vb}", f"G{lo}-{hi}", nm)
                    out[k] = (int((meas & g & m).sum()), int((chg & g & m).sum()), float(np.nanmedian(sc[meas & g & m])) if (meas & g & m).any() else None,
                              float(np.nanmedian(fA[meas & g & m] / eA[meas & g & m])) if (meas & g & m).any() else None)
for k, v in out.items():
    if v[0]: print(*k, "measured", v[0], "changed", v[1], f"rate {v[1]/v[0]:.3f}", "scatter_med", None if v[2] is None else round(v[2], 3), "S/N_A", None if v[3] is None else round(v[3], 1))
