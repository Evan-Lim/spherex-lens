"""
Cross-provenance examples: every image type gets BOTH labels, so a model
cannot learn "which kind of image pair is this" instead of "is this real".

  inj_null      real   sources planted into the production-like null pairs
  inj_band      real   sources planted into single-band null pairs
  fakemove_deep bogus  the production deep pair with epoch B shifted
                       0.15-1.0 px; detections within 4 px of any unshifted
                       deep-pair detection are skipped (could be genuine)

Writes ./data_cross/<field>.npz in the same format as build_dataset.py, with
src codes 8, 9, 10.
"""
import math
import os
import time
import traceback

import numpy as np
from scipy.ndimage import shift as nd_shift

import build_dataset as B
from build_dataset import harness, injection, config, SIGMA

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data_cross")
B.SRC_CODE.update({"inj_null": 8, "fakemove_deep": 9, "inj_band": 10})


def inject_into(field, ctx, sink, rng, src, runs_per_cat=12, per_image=6):
    """Like build_dataset.injections but for any (a, b) pair in ctx."""
    ea, eb = ctx["epoch_order"]
    a0, b0 = ctx["stacks"][ea], ctx["stacks"][eb]
    nm = ctx["noise_maps"]
    valid = harness.valid_mask([nm[ea], nm[eb]], ctx["excluded"], margin=config.EVAL_EDGE_MARGIN_PX)
    if not valid.any():
        return
    psf = ctx["psf"]
    stamp = psf["stamp"]
    k = float(np.sqrt((stamp ** 2).sum()))
    n1 = injection.matched_filter_noise(a0, stamp, valid) / k
    n2 = injection.matched_filter_noise(b0, stamp, valid) / k
    s1, s2 = harness.scalar_noise(nm[ea]), harness.scalar_noise(nm[eb])
    dt = ctx.get("dt_years") or 0.5
    avoid = [harness.detection_position(d) for d in ctx["detections"] if harness.detection_position(d)]
    for cat in ("mover", "brightening", "fading"):
        for _ in range(runs_per_cat):
            pos = injection.pick_positions(valid, per_image, rng, config.EVAL_INJECT_MIN_SEP_PX, avoid)
            if not pos:
                break
            srcs = []
            for (x, y) in pos:
                snr = float(np.exp(rng.uniform(np.log(3), np.log(80))))
                mu = float(rng.uniform(2, 30))
                srcs += injection.make_sources(cat, snr, mu, [(x, y)], rng, max(dt, 0.5),
                                               config.PIXSCALE_ARCSEC)
            a, b = injection.inject_pair(a0, b0, srcs, stamp, n1, n2, "psf", stamp)
            D, S = harness.subtract(a, b, s1, s2, psf)
            dets = harness.detect(S, max(dt, 0.5), SIGMA, config.PIXSCALE_ARCSEC)
            ictx = dict(ctx, stacks={ea: a, eb: b}, D=D, S=S, detections=dets,
                        raw_detections=dets, _ml_cache={})
            for s in srcs:
                m = injection.match_detection(dets, s["x2"], s["y2"], injection.EXPECTED_KIND[cat])
                if m is not None:
                    sink.add(dict(m, epochs=(ea, eb)), ictx, a, b, D, S, 1, src, s["snr"], s.get("mu", 0.0))


def null_pairs(field, rng):
    """Production-like null pair contexts (one per epoch with 2+ per band)."""
    by_epoch = {}
    for x in field["exposures"]:
        by_epoch.setdefault(x["epoch"], {}).setdefault(x["band"], []).append(x)
    for ep, bands in by_epoch.items():
        if not all(len(v) >= 2 for v in bands.values()):
            continue
        half_a, half_b = [], []
        for band, exps in bands.items():
            perm = rng.permutation(len(exps))
            half_a.append(exps[perm[0]]); half_b.append(exps[perm[1]])
        try:
            stacks, noise_maps, excluded, n_bands, extras = harness.coadd(field, {0: half_a, 1: half_b})
        except Exception:
            continue
        psf = harness.psf_from_extras(extras, [0, 1], [x["path"] for x in half_a + half_b], field["pixscale"])
        s1, s2 = harness.scalar_noise(noise_maps[0]), harness.scalar_noise(noise_maps[1])
        if not (np.isfinite(s1) and np.isfinite(s2)):
            continue
        D, S = harness.subtract(stacks[0], stacks[1], s1, s2, psf)
        dets = harness.detect(S, 0.5, SIGMA, config.PIXSCALE_ARCSEC)
        ctx = harness.make_ctx(field, stacks, noise_maps, excluded, n_bands, 0, 1, D, S, dets, psf,
                               epoch_mjd={0: None, 1: None}, extras=extras)
        ctx["dt_years"] = 0.5
        yield ctx


def band_pairs(field, rng, max_groups=6):
    from spherexlens.eval import null_test
    groups, _ = null_test.eligible_groups(field)
    keys = list(groups)
    rng.shuffle(keys)
    for key in keys[:max_groups]:
        exps = groups[key]
        perm = rng.permutation(len(exps))
        h = len(exps) // 2
        r = null_test.null_realisation(field, [exps[i] for i in perm[:h]],
                                       [exps[i] for i in perm[h:]], SIGMA, None, keep_ctx=True)
        if r and r.get("ctx"):
            c = r["ctx"]
            c["dt_years"] = 0.5
            yield c


def fakemove_deep(field, ctx, sink, rng, n_shifts=10):
    ea, eb = ctx["epoch_order"]
    a = ctx["stacks"][ea]
    s1, s2 = harness.scalar_noise(ctx["noise_maps"][ea]), harness.scalar_noise(ctx["noise_maps"][eb])
    nm = ctx["noise_maps"]
    valid = harness.valid_mask([nm[ea], nm[eb]], ctx["excluded"], margin=config.EVAL_EDGE_MARGIN_PX // 2)
    genuine = [harness.detection_position(d) for d in ctx["detections"] if harness.detection_position(d)]
    for _ in range(n_shifts):
        amp = rng.uniform(0.15, 1.0); ang = rng.uniform(0, 2 * np.pi)
        b = nd_shift(np.nan_to_num(ctx["stacks"][eb]), (amp * np.sin(ang), amp * np.cos(ang)),
                     order=3, mode="nearest")
        D, S = harness.subtract(a, b, s1, s2, ctx["psf"])
        dets = harness.detect(S, ctx["dt_years"], SIGMA, config.PIXSCALE_ARCSEC)
        sctx = dict(ctx, stacks={ea: a, eb: b}, D=D, S=S, detections=dets, raw_detections=dets, _ml_cache={})
        for d in dets:
            p = harness.detection_position(d)
            if p is None or not valid[int(p[0]), int(p[1])]:
                continue
            if any(math.hypot(p[0] - q[0], p[1] - q[1]) <= 4 for q in genuine):
                continue
            sink.add(dict(d, epochs=(ea, eb)), sctx, a, b, D, S, 0, "fakemove_deep", np.nan, amp)


def build_field(target, seed):
    t0 = time.time()
    rng = np.random.default_rng(seed)
    field = harness.load_field(os.path.join(B.REPO, "data_cache"), target)
    sink = B.Sink(target)
    for ctx in null_pairs(field, rng):
        inject_into(field, ctx, sink, rng, "inj_null")
    for ctx in band_pairs(field, rng):
        inject_into(field, ctx, sink, rng, "inj_band", runs_per_cat=4)
    deep = B.deep_ctx(field, rng)
    if deep is not None:
        fakemove_deep(field, deep, sink, rng)
    B.OUT = OUT
    n = sink.save()
    src = np.array(sink.src)
    counts = {k: int((src == v).sum()) for k, v in B.SRC_CODE.items() if (src == v).any()}
    return f"{target}: {n} {counts} [{time.time() - t0:.0f}s]"


def main():
    from concurrent.futures import ProcessPoolExecutor, as_completed
    names = harness.list_fields(os.path.join(B.REPO, "data_cache"))
    names = [n if isinstance(n, str) else n.get("target") for n in names]
    os.makedirs(OUT, exist_ok=True)
    todo = [n for n in names if not os.path.exists(os.path.join(OUT, f"{n}.npz"))]
    with ProcessPoolExecutor(max_workers=int(os.environ.get("WORKERS", "4"))) as pool:
        futs = {pool.submit(build_field, n, 5000 + i): n for i, n in enumerate(todo)}
        for fut in as_completed(futs):
            try:
                print(fut.result(), flush=True)
            except Exception:
                print(f"{futs[fut]}: FAILED\n{traceback.format_exc()}", flush=True)


if __name__ == "__main__":
    main()
