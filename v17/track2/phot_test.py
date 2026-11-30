"""Compare per-exposure photometry methods by the noise of fc on ordinary stars (one visit pair)."""
import sys, json, os, numpy as np
import build_patch as B
from astropy.io import fits
from astropy.wcs import WCS
def phot(ex, ra, dec, method):
    n, m = len(ra), len(ex)
    F = np.full((n, m), np.nan, np.float32); L = np.full((n, m), np.nan, np.float32)
    yy, xx = np.mgrid[-7:8, -7:8]; rr = np.hypot(yy, xx); ann = (rr >= 4) & (rr <= 7)
    for k, e in enumerate(ex):
        with fits.open(e["path"]) as h:
            img = h["IMAGE"].data.astype(float); fl = h["FLAGS"].data.astype(np.int64); var = h["VARIANCE"].data.astype(float)
            wcs = WCS(h["IMAGE"].header); fw = float(h["IMAGE"].header.get("PSF_FWHM") or 7.4)
        ll, x, y = B.lnlam_at(e, wcs, ra, dec); H, W = img.shape
        bad = ((fl & B.PHOT_BAD_BITS) != 0) | ~np.isfinite(img)
        sig = fw / 2.3548 / 6.15
        xi, yi = np.round(x).astype(int), np.round(y).astype(int)
        for s in np.where((xi >= 7) & (yi >= 7) & (xi < W - 7) & (yi < H - 7) & np.isfinite(ll))[0]:
            Y0, X0 = yi[s], xi[s]
            cut = img[Y0-7:Y0+8, X0-7:X0+8]; cb = bad[Y0-7:Y0+8, X0-7:X0+8]
            if cb[5:10, 5:10].any(): continue
            bgp = cut[ann & ~cb]
            if bgp.size < 20: continue
            c = cut - np.median(bgp)
            if method == "box5": f = c[5:10, 5:10].sum()
            elif method == "box3": f = c[6:9, 6:9].sum()
            else:   # psf-weighted (Gaussian at the exact sub-pixel position, pixel-integrated approx), 5x5
                dy, dx = y[s] - Y0, x[s] - X0
                g = np.exp(-((yy[5:10, 5:10] - dy) ** 2 + (xx[5:10, 5:10] - dx) ** 2) / (2 * (sig ** 2 + 1 / 12)))
                g /= g.sum(); f = (c[5:10, 5:10] * g).sum() / (g ** 2).sum()
            F[s, k] = f; L[s, k] = ll[s]
    return F, L
patch = sys.argv[1]
J, ex = B.load_meta(patch); ra0, dec0 = J["ra"], J["dec"]
st = B.star_list(json.load(open(os.path.join(B.HERE, "catalogs", f"{patch}.json"))), ra0, dec0, 0.075)
sel = np.where(np.isfinite(st["gmag"]) & (st["gmag"] < 17.5))[0]
ra, dec = st["ra"][sel], st["dec"][sel]
nv = 1 + max(e["visit"] for e in ex); vidx = {v: [k for k, e in enumerate(ex) if e["visit"] == v] for v in range(nv)}
pairs = [(a, b) for a in range(nv) for b in range(a + 1, nv) if min(len(vidx[a]), len(vidx[b])) >= B.MIN_VISIT][:1]
va, vb = pairs[0]
c0 = np.cos(np.radians(dec0)); dx = (((ra - ra0 + 180) % 360) - 180) * c0 * 60; dy = (dec - dec0) * 60
ordn = ~st["is_var"][sel] & ~st["near_var"][sel]; iso = np.nan_to_num(st["dom"][sel]) >= 0.5; g = st["gmag"][sel]
for method in ("box5", "box3", "psf"):
    F, L = phot(ex, ra, dec, method); E = np.ones_like(F)
    res = B.pair_ratio(F, E, L, ex, vidx[va], vidx[vb])
    lr = np.log(res["A"][0]); ens = ordn & iso & (res["A"][1] >= 3)
    model, zn = B.zp_model(lr, st["bprp"][sel], dx, dy, ens)
    fc = np.exp(lr - model(st["bprp"][sel], dx, dy)) - 1
    out = []
    for lo, hi in ((0, 14), (14, 15.5), (15.5, 17.5)):
        m = ordn & iso & (g >= lo) & (g < hi) & np.isfinite(fc) & (res["A"][1] >= 2)
        out.append(f"G{lo}-{hi}: n={m.sum()} MAD={1.4826*np.median(np.abs(fc[m]-np.median(fc[m]))):.3f}" if m.sum() >= 5 else f"G{lo}-{hi}: n={m.sum()}")
    print(patch, f"{va}-{vb}", method, " | ".join(out), flush=True)
