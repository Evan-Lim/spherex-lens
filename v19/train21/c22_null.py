"""S5 (audit22 P28): the website-mode fake test on the new v19 fields (c21_null.py ran it on the 18 website fields only).

Per visit: the exposures of every detector are split at random into two halves, each half co-added across all detectors,
subtracted, searched in the all / blue / red stacks (run with SPHEREX_DETECTION_STACKS=all,blue,red), triaged with the
website rules and scored by the served model.  Nothing can change between two halves of one visit, so every detection
is a fake.  Up to MAX_VISITS visits x SPLITS splits per field.  Rows carry the same inputs as the training rows.

The fields: NULL_FIELDS = every 8th training field and every 2nd locked-test field (test22.json) of the new v19 fields,
about 120.  Fakes of locked-test fields are kept apart (field name in test22.json) and only ever used for the final test.
Output: out/c22_null_<field>.json.  usage (repo venv, cwd spherex-lens):  python c22_null.py [fields...]"""
import json, os, sys, time
import numpy as np

sys.argv, _ARGS = sys.argv[:1], sys.argv[1:]
import a21_website as A                                    # noqa: E402  (field building, model, harness)
from spherexlens.eval import null_test as N                # noqa: E402
from catalog_tools import propagate_catalogs               # noqa: E402
from step4_triage import triage                            # noqa: E402

MAX_VISITS, SPLITS = 3, 2
HERE = os.path.dirname(os.path.abspath(__file__))


def null_fields():
    F = json.load(open(os.path.join(HERE, "fields21.json")))
    test = set(json.load(open(os.path.join(HERE, "test22.json")))["test"])
    new = [f["name"] for f in F if f["kind"] in ("lpv2", "lpv1", "rrl", "yso2", "gc2", "rand")]
    tr = [n for n in new if n not in test]; te = [n for n in new if n in test]
    return sorted(tr[::8] + te[::2])


def run(name):
    t0 = time.time()
    rng = np.random.default_rng(20261127)
    _, _, cache_dir, cat_f = A.where(name)
    J, ex = A.load_meta(name, cache_dir)
    ra0, dec0 = J["ra"], J["dec"]
    cat = json.load(open(cat_f))
    exps = [dict(path=e["path"], epoch=int(e["visit"]), band=f"SPHEREx-D{e['det']}", mjd=e["mjd"], obs_id=e.get("obs"), index=i)
            for i, e in enumerate(ex)]
    field = dict(target=name, meta={"meta": {"ra": ra0, "dec": dec0}}, ra=ra0, dec=dec0, npix=int(A.config.NPIX),
                 pixscale=float(A.config.PIXSCALE_ARCSEC), wcs=A.make_target_wcs(ra0, dec0, npix=int(A.config.NPIX)),
                 catalogs=cat.get("repo") or {}, exposures=exps,
                 epoch_mjd={v: float(np.mean([x["mjd"] for x in exps if x["epoch"] == v])) for v in {x["epoch"] for x in exps}})
    mjds = [x["mjd"] for x in exps if x["mjd"]]
    cats = propagate_catalogs(field["catalogs"], float(np.mean(mjds)) if mjds else None)
    groups = A.harness.groups_by_epoch_band(field)
    epochs = sorted({k[0] for k in groups})
    if len(epochs) > MAX_VISITS:
        epochs = [epochs[int(round(i))] for i in np.linspace(0, len(epochs) - 1, MAX_VISITS)]
    rows, reals = [], []
    for ep in epochs:
        slots = {k: v for k, v in groups.items() if k[0] == ep and len(v) >= 2}
        if not slots:
            continue
        for s in range(SPLITS):
            Ah, Bh = [], []
            for k, xs in slots.items():
                perm = rng.permutation(len(xs)); h = len(xs) // 2
                Ah += [xs[i] for i in perm[:h]]; Bh += [xs[i] for i in perm[h:]]
            try:
                r = N.null_realisation(field, Ah, Bh, keep_ctx=True)
            except Exception as exc:
                reals.append({"epoch": ep, "split": s, "error": f"{type(exc).__name__}: {exc}"}); continue
            if r is None:
                continue
            frac = float(field["npix"] ** 2) / max(r["valid_npix"], 1)
            reals.append({"epoch": ep, "split": s, "n_a": len(Ah), "n_b": len(Bh), "n_det": len(r["detections"]), "area_scale": frac})
            dets, ctx = r["detections"], r.get("ctx")
            if not dets or ctx is None:
                continue
            A.serve.score_detections(dets, ctx, A.bundle)
            F, on_star = A.v18.vectors(dets, ctx)
            X = A.v19feat.extra(dets, ctx, {0: Ah, 1: Bh}, 0, 1)
            for d, f, st, xe in zip(dets, F, on_star, X):
                try:
                    c = triage(d, field["ra"], field["dec"], field["npix"], field["pixscale"], cats,
                               wcs=field["wcs"], context={"baseline_years": None}).get("category")
                except Exception:
                    c = None
                rows.append({"field": name, "epoch": ep, "split": s, "cat": c, "p": (d.get("ml") or {}).get("real_bogus"),
                             "kind": d.get("kind"), "snr": d.get("snr"), "on_star": bool(st), "stack": d.get("stack", "all"),
                             "stack_s": d.get("stack_s") or {}, "area_scale": frac,
                             "F": [None if not np.isfinite(x) else float(x) for x in f],
                             "X": [None if not np.isfinite(x) else float(x) for x in xe]})
    json.dump({"field": name, "realisations": reals, "rows": rows}, open(os.path.join(A.OUT, f"c22_null_{name}.json"), "w"))
    print(f"{name:16s} realisations={len(reals):3d} detections={len(rows):5d} [{time.time() - t0:.0f}s]", flush=True)


if __name__ == "__main__":
    if os.environ.get("SPHEREX_DETECTION_STACKS", "all") == "all":
        sys.exit("run with SPHEREX_DETECTION_STACKS=all,blue,red")
    for n in _ARGS or null_fields():
        if os.path.exists(os.path.join(A.OUT, f"c22_null_{n}.json")) and "--force" not in _ARGS:
            continue
        if not n.startswith("--"):
            run(n)
    print("done")
