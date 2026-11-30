"""v19 engineered features (report section 4, E1-E4), computed from the same ctx the website builds.

  E1  wavelength mismatch AT THE DETECTION: ln(lambda) each exposure sees at the detection's sky position, per
      detector averaged over that visit's exposures; mismatch between the two visits (max |d| over detectors,
      and the signed mean), plus the colour of the nearest catalogue star (Gaia BP-RP, WISE W1-W2) and the
      product mismatch x colour (a star's expected fake change grows with both).
  E2  local noise: robust scatter of the difference map S in a ring (8-20 px) around the detection, and the
      detection S/N divided by it.
  E3  mover shape: dipole lobe separation / PSF FWHM; strongest opposite-sign S within 1.5 FWHM (a mover whose
      second blob is below the threshold still leaves one).
  E4  bright-star halo: distance to the nearest saturating star in units of its mask radius, and its magnitude.

Pure functions of (detections, ctx, groups); exposures' wavelength geometry comes from the FITS headers
(CRPIX1A/CRPIX2A + DETECTOR), which website and Track-4 cut-outs both carry.
"""
import functools
import warnings
import numpy as np
from astropy.io import fits
from astropy.wcs import WCS
from spherexlens.ingest import lvf
from spherexlens.eval import harness
from catalog_tools import bright_mask_radius

NAMES = ["e1_dlnlam_max", "e1_dlnlam_mean", "e1_bprp", "e1_w1w2", "e1_pred",
         "e2_s_ring_mad", "e2_snr_over_ring",
         "e3_sep_over_fwhm", "e3_opposite_peak",
         "e4_bright_r_over_mask", "e4_bright_mag"]


@functools.lru_cache(maxsize=4096)
def _geom(path):
    with fits.open(path) as h:
        hd = h["IMAGE"].header
        return WCS(hd), (float(hd["CRPIX1A"]), float(hd["CRPIX2A"])), int(hd["DETECTOR"])


def lnlam(path, ra, dec):
    """ln wavelength (um) at sky positions (arrays) for one exposure; NaN off the detector."""
    w, crpa, det = _geom(path)
    x, y = w.all_world2pix(np.asarray(ra, float), np.asarray(dec, float), 0, quiet=True)
    X = (x + 1) - crpa[0]; Y = (y + 1) - crpa[1]
    xs, ys, lam = lvf._tables()[det]
    i = np.clip(np.searchsorted(ys, Y) - 1, 0, len(ys) - 2); j = np.clip(np.searchsorted(xs, X) - 1, 0, len(xs) - 2)
    ty = (Y - ys[i]) / (ys[i + 1] - ys[i]); tx = (X - xs[j]) / (xs[j + 1] - xs[j])
    val = ((1 - ty) * (1 - tx) * lam[i, j] + (1 - ty) * tx * lam[i, j + 1] + ty * (1 - tx) * lam[i + 1, j] + ty * tx * lam[i + 1, j + 1])
    ok = (X >= 1) & (X <= 2040) & (Y >= 1) & (Y <= 2040) & (val > 0)
    return np.where(ok, np.log(np.where(val > 0, val, 1.0)), np.nan)


def _det_of(path):
    return _geom(path)[2]


def _nearest(cat_rows, ra, dec, max_arcsec):
    if not cat_rows:
        return None
    a = np.array([s["ra"] for s in cat_rows], float); d = np.array([s["dec"] for s in cat_rows], float)
    sep = np.hypot((a - ra) * np.cos(np.radians(dec)), d - dec) * 3600
    k = int(np.argmin(sep))
    return cat_rows[k] if sep[k] <= max_arcsec else None


def extra(dets, ctx, groups, ea, eb):
    """[n_det, len(NAMES)] float32.  groups = {ea: [exposure dicts with 'path'], eb: [...]}."""
    n = len(dets)
    out = np.full((n, len(NAMES)), np.nan, np.float32)
    if not n:
        return out
    wcs, S = ctx["wcs"], ctx["S"]
    cats = ctx.get("raw_catalogs") or {}
    gaia, wise = cats.get("gaia") or [], cats.get("wise") or []
    fwhm = float((ctx.get("psf") or {}).get("fwhm_px") or 3.6)
    pos = [harness.detection_position(d) for d in dets]
    pix = np.array([(p[1], p[0]) if p else (np.nan, np.nan) for p in pos], float)
    ra, dec = wcs.pixel_to_world_values(pix[:, 0], pix[:, 1])
    ra, dec = np.asarray(ra, float), np.asarray(dec, float)
    # ---- E1: per detector, mean ln(lambda) of each visit at every detection position
    per = {}
    for v in (ea, eb):
        for x in groups.get(v) or []:
            try:
                per.setdefault((v, _det_of(x["path"])), []).append(lnlam(x["path"], ra, dec))
            except Exception:
                continue
    diffs = []
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)      # a detector with no data here gives NaN
        for det in sorted({k[1] for k in per}):
            if (ea, det) in per and (eb, det) in per:
                diffs.append(np.nanmean(per[(eb, det)], axis=0) - np.nanmean(per[(ea, det)], axis=0))
    if diffs:
        D = np.vstack(diffs)
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            out[:, 0] = np.nanmax(np.abs(D), axis=0)
            out[:, 1] = np.nanmean(D, axis=0)
    bright = []
    for cat, rows in (("gaia", gaia), ("wise", wise)):
        for s in rows:
            try:
                r = bright_mask_radius(cat, s)
            except Exception:
                r = None
            if r:
                bright.append((s["ra"], s["dec"], r, s.get("gmag") if cat == "gaia" else s.get("w1")))
    ny, nx = S.shape
    yy, xx = np.mgrid[0:ny, 0:nx]
    for i, d in enumerate(dets):
        if pos[i] is None:
            continue
        g = _nearest(gaia, ra[i], dec[i], 6.0)
        if g is not None and g.get("bpmag") is not None and g.get("rpmag") is not None:
            out[i, 2] = float(g["bpmag"]) - float(g["rpmag"])
        w = _nearest(wise, ra[i], dec[i], 6.0)
        if w is not None and w.get("w1") is not None and w.get("w2") is not None:
            out[i, 3] = float(w["w1"]) - float(w["w2"])
        col = out[i, 2] if np.isfinite(out[i, 2]) else (out[i, 3] if np.isfinite(out[i, 3]) else np.nan)
        out[i, 4] = out[i, 1] * col if np.isfinite(col) else np.nan
        # ---- E2: ring scatter of S
        y0, x0 = pos[i]
        r = np.hypot(yy - y0, xx - x0)
        ring = S[(r >= 8) & (r <= 20)]
        ring = ring[np.isfinite(ring) & (np.abs(ring) < 5)]
        if ring.size > 30:
            mad = 1.4826 * float(np.median(np.abs(ring - np.median(ring))))
            out[i, 5] = mad
            out[i, 6] = abs(float(d.get("snr") or 0)) / mad if mad > 0 else np.nan
        # ---- E3: mover shape
        if d.get("kind") == "dipole" and d.get("pos_minus") is not None and d.get("pos_plus") is not None:
            sep = np.hypot(d["pos_plus"][0] - d["pos_minus"][0], d["pos_plus"][1] - d["pos_minus"][1])
            out[i, 7] = sep / fwhm
        near = (r <= 1.5 * fwhm) & np.isfinite(S)
        if near.any():
            if d.get("kind") == "monopole_negative":
                out[i, 8] = float(np.max(S[near]))
            else:
                out[i, 8] = float(-np.min(S[near]))
        # ---- E4: nearest saturating star, distance in units of its mask radius
        if bright:
            best = None
            for bra, bdec, rad, mag in bright:
                sep = np.hypot((bra - ra[i]) * np.cos(np.radians(dec[i])), bdec - dec[i]) * 3600 / rad
                if best is None or sep < best[0]:
                    best = (sep, mag)
            if best[0] <= 3.0:
                out[i, 9] = best[0]
                out[i, 10] = np.nan if best[1] is None else float(best[1])
    return out
