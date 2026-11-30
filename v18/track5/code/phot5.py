"""Native-pixel helpers on single-exposure cut-outs: load, sky->pixel, aperture photometry, real-star PSF templates."""
import math

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS
import warnings
warnings.filterwarnings("ignore")

APER_R = 2.0
ANN = (4.0, 7.0)
BAD = (1 << 0) | (1 << 1) | (1 << 2) | (1 << 6) | (1 << 9) | (1 << 10) | (1 << 11) | (1 << 15) | (1 << 17)


class Cut:
    def __init__(self, path):
        with fits.open(path) as h:
            self.img = h["IMAGE"].data.astype(np.float64)
            self.flags = h["FLAGS"].data.astype(np.int64)
            self.var = h["VARIANCE"].data.astype(np.float64)
            self.hdr = h["IMAGE"].header.copy()
            self.wcs = WCS(h["IMAGE"].header)
        self.path = path
        self.H, self.W = self.img.shape
        self.fwhm_px = float(self.hdr.get("PSF_FWHM") or 7.4) / 6.15

    def pix(self, ra, dec):
        ra = np.atleast_1d(np.asarray(ra, float)); dec = np.atleast_1d(np.asarray(dec, float))
        try:
            xy = self.wcs.all_world2pix(np.c_[ra, dec], 0, tolerance=1e-8, maxiter=100, quiet=True)
        except Exception:
            xy = self.wcs.wcs_world2pix(np.c_[ra, dec], 0)
        return xy[:, 0], xy[:, 1]

    def sky(self, x, y):
        r, d = self.wcs.all_pix2world(np.c_[np.atleast_1d(x), np.atleast_1d(y)], 0).T
        return r, d

    def aper(self, x, y, r=APER_R, ann=ANN):
        """(flux, err, bkg, ok) in image units x pixels, centred at float (x, y)."""
        xi, yi = int(round(x)), int(round(y))
        R = int(math.ceil(ann[1])) + 1
        if not (R <= xi < self.W - R and R <= yi < self.H - R):
            return np.nan, np.nan, np.nan, False
        yy, xx = np.mgrid[yi - R:yi + R + 1, xi - R:xi + R + 1]
        rr = np.hypot(xx - x, yy - y)
        cut = self.img[yi - R:yi + R + 1, xi - R:xi + R + 1]
        fl = self.flags[yi - R:yi + R + 1, xi - R:xi + R + 1]
        v = self.var[yi - R:yi + R + 1, xi - R:xi + R + 1]
        ok_pix = np.isfinite(cut) & ((fl & BAD) == 0)
        a = (rr <= r)
        b = (rr >= ann[0]) & (rr <= ann[1]) & ok_pix
        if b.sum() < 10 or not ok_pix[a].all():
            return np.nan, np.nan, np.nan, False
        bg = np.median(cut[b])
        f = float((cut[a] - bg).sum())
        e = float(math.sqrt(np.nansum(v[a]) + (a.sum() * 1.2533 * 1.4826 * np.median(np.abs(cut[b] - bg))) ** 2 / b.sum()))
        return f, e, float(bg), True


def templates(cut, gaia, gmin=9.0, gmax=15.5, iso_arcsec=15.0, half=6, nmax=12, min_snr=20.0):
    """Real-star PSF templates from this exposure: isolated, unflagged Gaia stars.  Each template keeps its own
    sub-pixel phase (no resampling).  Returns list of dict(stamp (2h+1)^2 bkg-subtracted, flux, dx, dy)."""
    g = np.array([s["gmag"] for s in gaia]); ra = np.array([s["ra"] for s in gaia]); de = np.array([s["dec"] for s in gaia])
    sel = np.where((g >= gmin) & (g <= gmax))[0]
    out = []
    if not len(sel):
        return out
    x, y = cut.pix(ra[sel], de[sel])
    c = math.cos(math.radians(float(np.mean(de))))
    for k, j in enumerate(sel):
        if not (half + 2 <= x[k] < cut.W - half - 3 and half + 2 <= y[k] < cut.H - half - 3):
            continue
        d = np.hypot(((ra - ra[j] + 180) % 360 - 180) * c, de - de[j]) * 3600
        if ((d < iso_arcsec) & (d > 0.01) & (g < g[j] + 3.0)).any():
            continue
        xi, yi = int(round(x[k])), int(round(y[k]))
        st = cut.img[yi - half:yi + half + 1, xi - half:xi + half + 1]
        fl = cut.flags[yi - half:yi + half + 1, xi - half:xi + half + 1]
        yy, xx = np.mgrid[-half:half + 1, -half:half + 1]
        if not np.isfinite(st).all() or (fl[np.hypot(xx, yy) <= 3] & BAD).any():
            continue
        rr = np.hypot(xx - (x[k] - xi), yy - (y[k] - yi))
        bgpix = st[rr >= half - 1.5]
        bg = np.median(bgpix)
        s = st - bg
        s[rr >= half - 1.0] = 0.0                       # taper: template only inside r < half-1
        f, e, _, ok = cut.aper(x[k], y[k])
        if not ok or f <= 0 or f / e < min_snr:
            continue
        out.append(dict(stamp=s, flux=f, dx=float(x[k] - xi), dy=float(y[k] - yi), g=float(g[j]), snr=f / e))
        if len(out) >= nmax:
            break
    return out
