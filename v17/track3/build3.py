"""
astexam7 field builder: two single-exposure cut-outs (same detector, two epochs) ->
repo pipeline (co-add, ZOGY, detect) -> v16 feature blocks (X, stamps, CF, COL) + labels.

spec = {name, ra, dec, group, band,
        exposures: [{path, epoch, band, mjd, obs_id}],      # epoch 1 = earlier
        catalogs: {gaia, wise, vsx},
        asteroids: {epoch: [{designation, ra, dec, v_mag, ra_rate_arcsec_h, dec_rate_arcsec_h}]},
        gaia_const: {source_id: [A_proxy, A_ratio]}}      # Gaia DR3 photometric constancy
"""
import math
import os
import sys
import time
import traceback

import t3common as T
from t3common import np

FIELDS = os.path.join(T.HERE, "fields")
OUT = os.path.join(T.HERE, "astexam7")
os.makedirs(FIELDS, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

import config                                          # noqa: E402  (repo_v16)
from spherexlens.eval import harness                   # noqa: E402
from spherexlens.ml.features import extract_features, FEATURE_NAMES   # noqa: E402
from spherexlens.ml import v16 as V                    # noqa: E402

SIGMA = float(config.DETECTION_SIGMA)
PAIR_NAMES = ("pair_sep_arcsec", "pair_snr_ratio", "pair_n_opposite_60")


def numbered(designation):
    s = str(designation).strip()
    return s[:1].isdigit() and " " in s and not s.split(" ")[0].startswith(("19", "20")) or \
        (s.split(" ")[0].isdigit() and "(" in s)


def _gaia_steady(det_ra, det_dec, cats, ast_all, gconst, cmod_dom):
    """Steady-star label: bright, unflagged, uncatalogued-as-variable, photometrically constant Gaia star."""
    best = None
    for q in cats.get("gaia") or []:
        if q.get("gmag", 99) >= 17:
            continue
        s = T.sep(det_ra, det_dec, q["ra"], q["dec"])
        if s <= 4.0 and (best is None or q["gmag"] < best[1]["gmag"]):
            best = (s, q)
    if best is None:
        return None
    q = best[1]
    if str(q.get("var_flag") or "").upper() == "VARIABLE":
        return ("gaia_var", None)
    for v in cats.get("vsx") or []:
        if T.sep(det_ra, det_dec, v["ra"], v["dec"]) <= 10.0:
            return ("vsx", None)
    for a in ast_all:
        if T.sep(det_ra, det_dec, a["ra"], a["dec"]) <= 30.0:
            return None
    c = gconst.get(str(q.get("source_id")))
    if c is None or not np.isfinite(c[1]) or c[1] >= 1.5:
        return None
    if cmod_dom is not None and cmod_dom < 0.5:
        return None
    return ("steady_star", c[0])


def pair_features(dets, radec, wcs_scale=3.0):
    out = np.full((len(dets), 3), np.nan, np.float32)
    sign = np.array([-1 if d.get("kind") == "monopole_negative" else (1 if d.get("kind") == "monopole" else 0)
                     for d in dets])
    snr = np.array([float(d.get("snr") or np.nan) for d in dets])
    for i in range(len(dets)):
        if sign[i] == 0 or radec[i] is None:
            continue
        opp = [j for j in range(len(dets)) if sign[j] == -sign[i] and radec[j] is not None]
        if not opp:
            out[i, 2] = 0
            continue
        s = np.array([T.sep(*radec[i], *radec[j]) for j in opp])
        k = int(np.argmin(s))
        out[i] = (s[k], snr[opp[k]] / snr[i] if snr[i] else np.nan, int((s <= 60).sum()))
    return out


def build(spec):
    t0 = time.time()
    name = spec["name"]
    outp = os.path.join(OUT, f"{name}.npz")
    if os.path.exists(outp) and os.environ.get("OVERWRITE") != "1":
        return f"{name}: exists"
    # centre the field on the A cut-out (and require B to agree) so the 9' field is always covered
    from astropy.io import fits as _f
    from astropy.wcs import WCS as _W
    import warnings as _w
    _w.filterwarnings("ignore")
    cens = []
    for x in spec["exposures"]:
        h = _f.getheader(x["path"], "IMAGE")
        cens.append([float(v) for v in _W(h).pixel_to_world_values((h["NAXIS1"] - 1) / 2, (h["NAXIS2"] - 1) / 2)])
    if T.sep(*cens[0], *cens[1]) > 10.0:
        return f"{name}: SKIPPED cut-out centres disagree by {T.sep(*cens[0], *cens[1]):.0f}\""
    spec = dict(spec, ra=cens[0][0], dec=cens[0][1])
    meta = {"target": name, "meta": {"ra": spec["ra"], "dec": spec["dec"], "common": name, "type": "astexam7"},
            "paths": [x["path"] for x in spec["exposures"]], "epochs": [x["epoch"] for x in spec["exposures"]],
            "sources": [dict(x) for x in spec["exposures"]], "catalogs": spec["catalogs"]}
    T.jdump(meta, os.path.join(FIELDS, f"{name}_meta.json"))
    field = harness.load_field(FIELDS, name)
    eps = sorted(field["epoch_mjd"])
    if len(eps) < 2:
        return f"{name}: FAILED <2 epochs"
    ea, eb = eps[0], eps[-1]
    rng = np.random.default_rng(abs(hash(name)) % 2 ** 32)
    ctx = harness.run_pair(field, ea, eb, sigma=SIGMA, rng=rng)
    if ctx is None:
        return f"{name}: FAILED run_pair"
    dets = ctx["detections"]
    a, b, D, S = ctx["stacks"][ea], ctx["stacks"][eb], ctx["D"], ctx["S"]
    na = harness.scalar_noise(ctx["noise_maps"][ea]); nb = harness.scalar_noise(ctx["noise_maps"][eb])
    sd = V.robust(D)
    stats = V.pair_stats(a, b, D, S, na, nb, sd)
    try:
        cmod = V.colour_model(ctx, a, b, ea, eb)
    except Exception:
        cmod = None
    from catalog_tools import propagate_catalogs
    cats = propagate_catalogs(spec["catalogs"], field["epoch_mjd"].get(eb))
    ast = {int(k): v for k, v in (spec.get("asteroids") or {}).items()}
    ast_all = [q for v in ast.values() for q in v]
    rows = dict(X=[], stamps=[], y=[], kind=[], src=[], inj_snr=[], extra=[], CF=[], COL=[], ra=[], dec=[],
                vmag=[], rate=[], ast_epoch=[], ast_sep=[], designation=[])
    radec = []
    keep = []
    for d in dets:
        pos = harness.detection_position(d)
        if pos is None:
            radec.append(None); continue
        r, dd = field["wcs"].pixel_to_world_values(float(pos[1]), float(pos[0]))
        d["ra"], d["dec"] = float(r), float(dd)
        radec.append((float(r), float(dd)))
    pf_all = pair_features(dets, radec)
    for i, d in enumerate(dets):
        pos = harness.detection_position(d)
        if pos is None:
            continue
        try:
            f = extract_features(d, ctx)
        except Exception:
            continue
        y, x = int(pos[0]), int(pos[1])
        st = V.make_stamp(a, b, D, S, na, nb, sd, y, x)
        cf = V.ctx_row(st.astype(np.float32), stats)
        try:
            co = V.col_row(pos, cmod, a, b)
        except Exception:
            co = [np.nan] * len(V.COL)
        # ---- label
        lab, src, extra, vm, rate, aep, asep, des = -1, "unknown", 0.0, np.nan, np.nan, -1, np.nan, ""
        for e in (ea, eb):
            for q in ast.get(e, []):
                s_ = T.sep(d["ra"], d["dec"], q["ra"], q["dec"])
                if s_ <= T.MATCH_ARCSEC and (np.isnan(asep) or s_ < asep):
                    vm = q.get("v_mag") if q.get("v_mag") is not None else np.nan
                    rate = math.hypot(q.get("ra_rate_arcsec_h") or 0, q.get("dec_rate_arcsec_h") or 0)
                    aep, asep, des = e, s_, q["designation"]
        star_under = False
        if not np.isnan(asep):
            for g in cats.get("gaia") or []:
                if g.get("gmag", 99) <= 19.5 and abs(g["dec"] - d["dec"]) < 0.003 and T.sep(d["ra"], d["dec"], g["ra"], g["dec"]) <= 6.0:
                    star_under = True; break
        if not np.isnan(asep):
            if star_under:
                src = "asteroid_uncertain"          # on top of a star: could be the star's residual
            elif np.isfinite(vm) and vm > 19.0:
                src = "asteroid_uncertain"          # below single-exposure depth: 0/93 targets at V>=18.9 recovered
            elif np.isfinite(vm) and vm <= T.AST_VMAX and numbered(des):
                lab, src = 1, "asteroid"
            elif np.isfinite(vm) and vm > T.AST_VMAX:
                src = "asteroid_toofaint"
            else:
                src = "asteroid_uncertain"
            extra = float(asep)
        else:
            dom = co[3] if np.isfinite(co[3]) else None
            st_ = _gaia_steady(d["ra"], d["dec"], cats, ast_all, spec.get("gaia_const") or {}, dom)
            if st_ is not None:
                src = st_[0]
                if src == "steady_star":
                    lab, extra = 0, float(st_[1])
        rows["X"].append([float(f.get(n)) if f.get(n) is not None else np.nan for n in FEATURE_NAMES])
        rows["stamps"].append(st[0] if st.ndim == 4 else st)
        rows["y"].append(lab); rows["kind"].append(KIND.get(d.get("kind"), 3)); rows["src"].append(T.SRC[src])
        rows["inj_snr"].append(np.nan); rows["extra"].append(extra)
        rows["CF"].append(cf); rows["COL"].append(co)
        rows["ra"].append(d["ra"]); rows["dec"].append(d["dec"])
        rows["vmag"].append(vm); rows["rate"].append(rate); rows["ast_epoch"].append(aep)
        rows["ast_sep"].append(asep); rows["designation"].append(des)
        keep.append(i)
    n = len(rows["y"])
    pf = pf_all[keep] if keep else np.zeros((0, 3), np.float32)
    np.savez_compressed(
        outp,
        X=np.array(rows["X"], np.float32).reshape(n, len(FEATURE_NAMES)),
        stamps=np.array(rows["stamps"], np.float16).reshape(n, 4, 21, 21),
        y=np.array(rows["y"], np.int8), kind=np.array(rows["kind"], np.int8), src=np.array(rows["src"], np.int8),
        inj_snr=np.array(rows["inj_snr"], np.float32), extra=np.array(rows["extra"], np.float32),
        CF=np.array(rows["CF"], np.float32).reshape(n, len(V.CTX)), COL=np.array(rows["COL"], np.float32).reshape(n, len(V.COL)),
        ra=np.array(rows["ra"]), dec=np.array(rows["dec"]), vmag=np.array(rows["vmag"], np.float32),
        rate_arcsec_per_hr=np.array(rows["rate"], np.float32), ast_epoch=np.array(rows["ast_epoch"], np.int8),
        ast_sep_arcsec=np.array(rows["ast_sep"], np.float32), designation=np.array(rows["designation"]),
        pair_feats=pf, pair_feat_names=np.array(PAIR_NAMES),
        group=np.array(spec.get("group", name)), band=np.array(spec.get("band", "")),
        epoch_mjd=np.array([field["epoch_mjd"][ea], field["epoch_mjd"][eb]]),
        n_ast_in_field=np.array([len(ast.get(ea, [])), len(ast.get(eb, []))]),
        dlnlam=np.array(spec.get("dlnlam", np.nan), np.float32), side=np.array(spec.get("side", "")),
        lam_um=np.array([x.get("lam_um", np.nan) for x in spec["exposures"]], np.float32),
        partner_asteroids_checked=np.array(bool(spec.get("partner_asteroids_checked", True))))
    src = np.array(rows["src"])
    cnt = {k: int((src == v).sum()) for k, v in T.SRC.items() if (src == v).any()}
    return f"{name}: {n} det {cnt} [{time.time() - t0:.0f}s]"


KIND = {"dipole": 0, "monopole": 1, "monopole_negative": 2}


def run_specs(paths, workers=6):
    import json
    from concurrent.futures import ProcessPoolExecutor, as_completed
    specs = [json.load(open(p)) for p in paths]
    if os.environ.get("OVERWRITE") != "1":
        specs = [s for s in specs if not os.path.exists(os.path.join(OUT, f"{s['name']}.npz"))]
    print(f"{len(specs)} fields to build", flush=True)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_safe, s): s["name"] for s in specs}
        for fut in as_completed(futs):
            print(fut.result(), flush=True)


def _safe(spec):
    try:
        return build(spec)
    except Exception:
        return f"{spec['name']}: FAILED\n{traceback.format_exc()}"


if __name__ == "__main__":
    import glob
    pat = sys.argv[1] if len(sys.argv) > 1 else os.path.join(T.HERE, "specs2", "*.json")
    run_specs(sorted(glob.glob(pat)), int(os.environ.get("WORKERS", "6")))
