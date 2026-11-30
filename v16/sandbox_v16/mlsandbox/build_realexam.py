"""
The REAL EXAM: detections the pipeline makes on real sky, labelled REAL by an
independent source.  No planted fakes.

For every field and every epoch pair (consecutive pairs + first->last):
  * asteroid      JPL SB Identification (via the repository's asteroid check,
                  CADC SSOIS cross-check included) puts a known asteroid there
  * gaia_var      a Gaia DR3 star flagged VARIABLE within 6"
  * vsx           an AAVSO VSX variable within 10"
  * neowise_var   a position NEOWISE (2010-2024) found variable, within 6"
  * gaia_pm       a Gaia high-proper-motion star (repository answer key)
Every detection is saved; those with a source get label 1 and the source
name, the rest label -1 (unknown).  Writes ./realexam/<field>.npz
"""
import json
import math
import os
import sys
import time
import traceback

SB = os.path.dirname(os.path.abspath(__file__))
os.environ["SPHEREX_CACHE"] = os.path.join(SB, "jplcache")          # JPL cache in sandbox
os.environ["SPHEREX_ARCHIVE_CACHE"] = "true"
os.environ["SPHEREX_ASTEROID_TIME_BOX_S"] = "0"
os.makedirs(os.environ["SPHEREX_CACHE"], exist_ok=True)

import build_dataset as B                                            # noqa: E402
from build_dataset import harness, config, SIGMA, np                 # noqa: E402
from spherexlens.eval import answer_key                              # noqa: E402

OUT = os.path.join(SB, "realexam")
REPO_CACHE = os.path.join(B.REPO, "data_cache")
LABELS = {"asteroid": 20, "gaia_var": 21, "vsx": 22, "neowise_var": 23, "gaia_pm": 24, "unknown": 25}
B.SRC_CODE.update(LABELS)


def sep(ra1, dec1, ra2, dec2):
    c = math.cos(math.radians(dec1))
    return math.hypot((ra1 - ra2) * c, dec1 - dec2) * 3600.0


def pairs_for(field):
    eps = sorted({x["epoch"] for x in field["exposures"]}, key=lambda e: field["epoch_mjd"].get(e) or 0)
    out = [(a, b) for a, b in zip(eps, eps[1:])]
    if len(eps) > 2:
        out.append((eps[0], eps[-1]))
    return out


def neowise_variables(target):
    p = os.path.join(REPO_CACHE, f"{target}_neowise.json")
    if not os.path.exists(p):
        return []
    d = json.load(open(p))
    return [(q["ra"], q["dec"]) for q in d.get("positions", [])
            if (q.get("summary") or {}).get("variable")]


def label_detections(field, ctx, dets):
    """{index: source} for detections confirmed real by an independent source."""
    from catalog_tools import propagate_catalogs
    ea, eb = ctx["epoch_order"]
    cats = propagate_catalogs(field["catalogs"], field["epoch_mjd"].get(eb))
    gvar = [s for s in (cats.get("gaia") or []) if str(s.get("var_flag") or "").upper() == "VARIABLE"]
    vsx = cats.get("vsx") or []
    nvar = neowise_variables(field["target"])
    out = {}
    for i, d in enumerate(dets):
        ra, dec = d.get("ra"), d.get("dec")
        if ra is None:
            continue
        if any(sep(ra, dec, s["ra"], s["dec"]) <= 6.0 for s in gvar):
            out[i] = "gaia_var"
        elif any(sep(ra, dec, s["ra"], s["dec"]) <= 10.0 for s in vsx):
            out[i] = "vsx"
        elif any(sep(ra, dec, r, de) <= 6.0 for r, de in nvar):
            out[i] = "neowise_var"
    # high proper motion stars (repository answer key)
    nm = ctx["noise_maps"]
    valid = harness.valid_mask([nm[ea], nm[eb]], ctx["excluded"], margin=config.EVAL_EDGE_MARGIN_PX)
    key = answer_key.build_answer_key(field["catalogs"], field["epoch_mjd"].get(ea),
                                      field["epoch_mjd"].get(eb), field["wcs"], field["npix"], valid)
    answer_key.score(key, dets)
    for o in key:
        if o.get("_match") is not None and o["class"] == "high_pm_star":
            for i, d in enumerate(dets):
                if d is o["_match"]:
                    out[i] = "gaia_pm"
    # asteroids: the repository's own check (JPL sb_ident + SBDB + SSOIS)
    from spherexlens.triage import asteroids
    payload = {"ra": field["ra"], "dec": field["dec"], "detections": [
        {"kind": d["kind"], "snr": d["snr"], "category": "CANDIDATE", "verdict": "CANDIDATE",
         "position": harness.detection_position(d), "ra": d.get("ra"), "dec": d.get("dec"),
         "epochs": [ea, eb], "mjd_a": field["epoch_mjd"].get(ea), "mjd_b": field["epoch_mjd"].get(eb),
         "reasons": []} for d in dets]}
    exps = [x for x in field["exposures"] if x["epoch"] in (ea, eb) and x.get("mjd")]
    actx = {"ra": field["ra"], "dec": field["dec"], "npix": field["npix"],
            "pixscale_arcsec": field["pixscale"], "mjds": [x["mjd"] for x in exps],
            "epochs": [x["epoch"] for x in exps], "epoch_mjd": field["epoch_mjd"]}
    try:
        asteroids.check_asteroids(payload, actx)
    except Exception as e:
        print(f"  asteroid check failed: {e}", flush=True)
    for i, pd in enumerate(payload["detections"]):
        if (pd.get("asteroid") or {}).get("status") == "match":
            out[i] = "asteroid"
    return out, (payload.get("asteroid_check") or {}).get("status")


def build_field(target, seed):
    t0 = time.time()
    rng = np.random.default_rng(seed)
    field = harness.load_field(REPO_CACHE, target)
    sink = B.Sink(target)
    notes = []
    for ea, eb in pairs_for(field):
        ctx = harness.run_pair(field, ea, eb, sigma=SIGMA, rng=rng)
        if ctx is None:
            continue
        dets = ctx["detections"]
        for d in dets:
            p = harness.detection_position(d)
            ra, dec = field["wcs"].pixel_to_world_values(float(p[1]), float(p[0]))
            d["ra"], d["dec"] = float(ra), float(dec)
        labels, ast_status = label_detections(field, ctx, dets)
        notes.append(f"E{ea}->E{eb}: {len(dets)} det, {len(labels)} labelled, asteroid check {ast_status}")
        for i, d in enumerate(dets):
            src = labels.get(i, "unknown")
            sink.add(dict(d, epochs=(ea, eb)), ctx, ctx["stacks"][ea], ctx["stacks"][eb],
                     ctx["D"], ctx["S"], 1 if src != "unknown" else -1, src)
    B.OUT = OUT
    n = sink.save()
    src = np.array(sink.src)
    counts = {k: int((src == v).sum()) for k, v in LABELS.items() if (src == v).any()}
    return f"{target}: {n} detections {counts} [{time.time() - t0:.0f}s]  " + " | ".join(notes)


def main():
    from concurrent.futures import ProcessPoolExecutor, as_completed
    names = sys.argv[1:] or [n if isinstance(n, str) else n.get("target")
                             for n in harness.list_fields(REPO_CACHE)]
    os.makedirs(OUT, exist_ok=True)
    todo = [n for n in names if not os.path.exists(os.path.join(OUT, f"{n}.npz"))]
    with ProcessPoolExecutor(max_workers=int(os.environ.get("WORKERS", "4"))) as pool:
        futs = {pool.submit(build_field, n, 7000 + i): n for i, n in enumerate(todo)}
        for fut in as_completed(futs):
            try:
                print(fut.result(), flush=True)
            except Exception:
                print(f"{futs[fut]}: FAILED\n{traceback.format_exc()}", flush=True)


if __name__ == "__main__":
    main()
