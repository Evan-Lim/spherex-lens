"""
Realistic fake movers (misregistration glitches).

Measured on 10 DR1 fields (bright isolated Gaia stars, deep pair): the shift
between epochs is median 0.07 px (0.21"), 90 % < 0.13 px -- including centroid
noise.  The first fake movers used 0.15-1.0 px (2-14x too large), which made
strongly one-sided residuals that look like real variable stars.

Here the shift amplitude is log-normal with median 0.07 px, capped 0.01-0.25
px, applied (a) to production-like null pairs (src 40) and (b) to the
production deep pair, skipping genuine detections (src 41).
Writes ./data_fm2/<field>.npz
"""
import math
import os
import sys
import time
import traceback

import numpy as np
from scipy.ndimage import shift as nd_shift

import build_dataset as B
import build_cross as X
from build_dataset import harness, config, SIGMA

SB = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(SB, "data_fm2")
NEW_CACHE = os.path.join(SB, "newcache")
REPO_CACHE = os.path.join(B.REPO, "data_cache")
B.SRC_CODE.update({"fakemove_real": 40, "fakemove_deep_real": 41})


def amp(rng):
    return float(np.clip(np.exp(rng.normal(np.log(0.07), 0.5)), 0.01, 0.25))


def shifted_dets(field, ctx, sink, rng, src, n_shifts, genuine=()):
    ea, eb = ctx["epoch_order"]
    a = ctx["stacks"][ea]
    s1, s2 = harness.scalar_noise(ctx["noise_maps"][ea]), harness.scalar_noise(ctx["noise_maps"][eb])
    nm = ctx["noise_maps"]
    valid = harness.valid_mask([nm[ea], nm[eb]], ctx["excluded"], margin=config.EVAL_EDGE_MARGIN_PX // 2)
    for _ in range(n_shifts):
        r = amp(rng); ang = rng.uniform(0, 2 * np.pi)
        b = nd_shift(np.nan_to_num(ctx["stacks"][eb]), (r * np.sin(ang), r * np.cos(ang)), order=3, mode="nearest")
        D, S = harness.subtract(a, b, s1, s2, ctx["psf"])
        dets = harness.detect(S, ctx.get("dt_years") or 0.5, SIGMA, config.PIXSCALE_ARCSEC)
        sctx = dict(ctx, stacks={ea: a, eb: b}, D=D, S=S, detections=dets, raw_detections=dets, _ml_cache={})
        for d in dets:
            p = harness.detection_position(d)
            if p is None or not valid[int(p[0]), int(p[1])]:
                continue
            if any(math.hypot(p[0] - q[0], p[1] - q[1]) <= 4 for q in genuine):
                continue
            sink.add(dict(d, epochs=(ea, eb)), sctx, a, b, D, S, 0, src, np.nan, r)


def build_field(target, seed):
    t0 = time.time()
    rng = np.random.default_rng(seed)
    cache = NEW_CACHE if os.path.exists(os.path.join(NEW_CACHE, f"{target}_meta.json")) else REPO_CACHE
    field = harness.load_field(cache, target)
    sink = B.Sink(target)
    for ctx in X.null_pairs(field, rng):
        shifted_dets(field, ctx, sink, rng, "fakemove_real", 10)
    deep = B.deep_ctx(field, rng)
    if deep is not None:
        gen = [harness.detection_position(d) for d in deep["detections"] if harness.detection_position(d)]
        shifted_dets(field, deep, sink, rng, "fakemove_deep_real", 12, gen)
    B.OUT = OUT
    n = sink.save()
    return f"{target}: {n} realistic fake-mover glitches [{time.time() - t0:.0f}s]"


def main():
    from concurrent.futures import ProcessPoolExecutor, as_completed
    names = [n if isinstance(n, str) else n.get("target") for n in harness.list_fields(REPO_CACHE)] + \
            [n if isinstance(n, str) else n.get("target") for n in harness.list_fields(NEW_CACHE)]
    os.makedirs(OUT, exist_ok=True)
    todo = [n for n in names if not os.path.exists(os.path.join(OUT, f"{n}.npz"))]
    with ProcessPoolExecutor(max_workers=int(os.environ.get("WORKERS", "4"))) as pool:
        futs = {pool.submit(build_field, n, 41000 + i): n for i, n in enumerate(todo)}
        for fut in as_completed(futs):
            try:
                print(fut.result(), flush=True)
            except Exception:
                print(f"{futs[fut]}: FAILED\n{traceback.format_exc()}", flush=True)


if __name__ == "__main__":
    main()
