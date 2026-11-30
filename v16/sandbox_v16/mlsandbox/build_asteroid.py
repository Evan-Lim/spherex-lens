"""
Realistic asteroid examples.

A real asteroid crosses a 9' field in hours, while one SPHEREx epoch spans
days, so it sits in ONE exposure of the stack (one detector band, that
exposure's own PSF and noise) and is diluted by the co-add -- not a clean
point source added to the finished stack like the earlier injections.

Here: take the deep pair's exposures, add point sources to the IMAGE of ONE
exposure (native 6.2" pixels, Gaussian with that file's PSF_FWHM, SNR 5-150
in that single exposure), re-co-add with the repository's own code, subtract,
detect.  A detection within 2.5 px of the planted position is a REAL
asteroid-like example (src 30).  Writes ./data_ast/<field>.npz
"""
import io
import math
import os
import sys
import time
import traceback

import build_dataset as B
from build_dataset import harness, config, SIGMA, np

from astropy.io import fits
from astropy.wcs import WCS
from step2_coadd import BAD_BITS

SB = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(SB, "data_ast")
NEW_CACHE = os.path.join(SB, "newcache")
REPO_CACHE = os.path.join(B.REPO, "data_cache")
B.SRC_CODE.update({"ast_like": 30})
NATIVE = 6.2


def load_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def plant(path, sources, rng):
    """FITS bytes of one exposure with Gaussian point sources added."""
    with fits.open(io.BytesIO(load_bytes(path))) as h:
        img = h["IMAGE"].data.astype(np.float64)
        var = h["VARIANCE"].data.astype(np.float64) if "VARIANCE" in h else None
        flags = h["FLAGS"].data if "FLAGS" in h else None
        fwhm = float(h["IMAGE"].header.get("PSF_FWHM", 7.5))
        wcs = WCS(h["IMAGE"].header)
        sig = fwhm / 2.355 / NATIVE
        yy, xx = np.mgrid[0:img.shape[0], 0:img.shape[1]]
        placed = []
        for (ra, dec, snr) in sources:
            x, y = (float(v) for v in wcs.world_to_pixel_values(ra, dec))
            if not (4 <= x < img.shape[1] - 4 and 4 <= y < img.shape[0] - 4):
                continue
            yi, xi = int(round(y)), int(round(x))
            # only genuinely bad pixels block a plant: the SOURCE flag marks
            # pixels on known stars and covers most of a crowded field
            if flags is not None and np.any(flags[yi - 1:yi + 2, xi - 1:xi + 2] & BAD_BITS):
                continue
            P = np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * sig ** 2))
            P /= P.sum()
            s_pix = math.sqrt(float(np.nanmedian(var[yi - 3:yi + 4, xi - 3:xi + 4]))) if var is not None \
                else float(np.nanstd(img))
            flux = snr * s_pix / math.sqrt(float((P ** 2).sum()))
            img += flux * P
            placed.append((ra, dec, snr))
        h["IMAGE"].data = img.astype(np.float32)
        buf = io.BytesIO()
        h.writeto(buf)
    return buf.getvalue(), placed


def build_field(target, seed, runs=25, per_run=10):
    t0 = time.time()
    rng = np.random.default_rng(seed)
    cache = NEW_CACHE if os.path.exists(os.path.join(NEW_CACHE, f"{target}_meta.json")) else REPO_CACHE
    field = harness.load_field(cache, target)
    pair = harness.deep_pair(field)
    if pair is None:
        return f"{target}: no epoch pair"
    ea, eb = pair
    base = harness.run_pair(field, ea, eb, sigma=SIGMA, rng=rng)
    if base is None:
        return f"{target}: pair failed"
    groups = harness.pair_exposures(field, ea, eb)
    nm = base["noise_maps"]
    valid = harness.valid_mask([nm[ea], nm[eb]], base["excluded"], margin=config.EVAL_EDGE_MARGIN_PX)
    existing = [harness.detection_position(d) for d in base["detections"] if harness.detection_position(d)]
    sink = B.Sink(target)
    psf = base["psf"]
    for _ in range(runs):
        ep = ea if rng.random() < 0.5 else eb
        exp = groups[ep][int(rng.integers(len(groups[ep])))]
        pos = harness.injection.pick_positions(valid, per_run, rng, 20, existing) \
            if hasattr(harness, "injection") else None
        if pos is None:
            from spherexlens.eval import injection
            pos = injection.pick_positions(valid, per_run, rng, 20, existing)
        srcs = []
        for (x, y) in pos:
            ra, dec = (float(v) for v in field["wcs"].pixel_to_world_values(x, y))
            srcs.append((ra, dec, float(np.exp(rng.uniform(np.log(20), np.log(600))))))
        data, placed = plant(exp["path"], srcs, rng)
        if not placed:
            continue
        g2 = {e: [dict(x, path=(data if x is exp else x["path"])) for x in groups[e]] for e in (ea, eb)}
        stacks, noise_maps, excluded, n_bands, extras = harness.coadd(field, g2)
        s1, s2 = harness.scalar_noise(noise_maps[ea]), harness.scalar_noise(noise_maps[eb])
        D, S = harness.subtract(stacks[ea], stacks[eb], s1, s2, psf)
        dets = harness.detect(S, base["dt_years"], SIGMA, config.PIXSCALE_ARCSEC)
        ctx = harness.make_ctx(field, stacks, noise_maps, excluded, n_bands, ea, eb, D, S, dets, psf,
                               extras=extras)
        ctx["dt_years"] = base["dt_years"]
        used = set()
        for (ra, dec, snr) in placed:
            x, y = (float(v) for v in field["wcs"].world_to_pixel_values(ra, dec))
            best, bj = 2.5, None
            for j, d in enumerate(dets):
                p = harness.detection_position(d)
                if p is None or j in used:
                    continue
                dist = math.hypot(p[0] - y, p[1] - x)
                if dist <= best:
                    best, bj = dist, j
            if bj is not None:
                used.add(bj)
                sink.add(dict(dets[bj], epochs=(ea, eb)), ctx, stacks[ea], stacks[eb], D, S, 1,
                         "ast_like", snr, 1.0 if ep == eb else -1.0)
    B.OUT = OUT
    n = sink.save()
    return f"{target}: {n} asteroid-like examples [{time.time() - t0:.0f}s]"


def main():
    from concurrent.futures import ProcessPoolExecutor, as_completed
    names = sys.argv[1:] or ([n if isinstance(n, str) else n.get("target") for n in harness.list_fields(REPO_CACHE)]
                             + [n if isinstance(n, str) else n.get("target") for n in harness.list_fields(NEW_CACHE)])
    os.makedirs(OUT, exist_ok=True)
    todo = [n for n in names if not os.path.exists(os.path.join(OUT, f"{n}.npz"))]
    with ProcessPoolExecutor(max_workers=int(os.environ.get("WORKERS", "4"))) as pool:
        futs = {pool.submit(build_field, n, 31000 + i): n for i, n in enumerate(todo)}
        for fut in as_completed(futs):
            try:
                print(fut.result(), flush=True)
            except Exception:
                print(f"{futs[fut]}: FAILED\n{traceback.format_exc()}", flush=True)


if __name__ == "__main__":
    main()
