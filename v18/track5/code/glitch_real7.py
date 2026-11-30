"""L1 on Track 2's realexam7 (co-add mode): copy every realexam7/<patch>.npz into track5/glitch8/<patch>.npz with
mode="coadd" (per row), glitch_type, glitch_rule, and y=0/src=50 for real glitch rows.
Rule (same as astexam8, adapted to co-adds): no Gaia G<=20 within 6", no known asteroid (JPL sb_ident per visit,
moved linearly to every exposure time of the visit) within 12.3", and
  (a) artefact FLAGS in the core (r<=2 native px) of a MAJORITY of the exposures co-added into the visit holding the
      detection's flux (+blob -> later visit, -blob -> earlier visit, dipole/other -> both visits): with 10-40 exposures
      per co-add a single flagged exposure is chance (~10 % per exposure) and is masked by the co-add anyway; or
  (b) a Gaia G<=10 star within 30".
    python glitch_real7.py
"""
import glob
import json
import math
import os
import sys
import warnings

import t5
from t5 import np
import sbq5
import label5
warnings.filterwarnings("ignore")

T2 = os.path.join(t5.ROOT, "track2")
OUT = os.path.join(t5.HERE, "glitch8"); os.makedirs(OUT, exist_ok=True)
sys.path.insert(0, T2)
cwd = os.getcwd()
import build_patch as BP          # noqa: E402  (read-only use of its helpers; it chdirs into repo_v16)
# (stay in repo_v16: lvf tables are read relative to it)


def visit_asteroids(patch, ex, ra0, dec0):
    """{visit: [(ra, dec, designation, v)]} positions at every exposure time of the visit."""
    out = {}
    for v in sorted({e["visit"] for e in ex}):
        ts = [e["mjd"] for e in ex if e["visit"] == v]
        tm = float(np.mean(ts)); span_h = (max(ts) - min(ts)) * 24
        hw = 0.5 + min(span_h * 100 / 3600, 3.0)            # 100"/h fast movers stay in the box
        hw = math.ceil(hw * 10) / 10
        rows = sbq5.query(ra0, dec0, round(tm, 4), min(hw / max(math.cos(math.radians(dec0)), 0.2), 9.9), hw)
        pos = []
        for q in rows:
            rr = q.get("ra_rate_arcsec_h"); dr = q.get("dec_rate_arcsec_h")
            rr = 0.0 if rr is None or not np.isfinite(rr) else rr; dr = 0.0 if dr is None or not np.isfinite(dr) else dr
            for t in sorted(set(round(x, 3) for x in ts)):
                dt_h = (t - round(tm, 4)) * 24
                pos.append((q["ra"] + rr * dt_h / 3600 / max(math.cos(math.radians(q["dec"])), 1e-3), q["dec"] + dr * dt_h / 3600,
                            q["designation"], q.get("v_mag")))
        out[v] = pos
    return out


def run(patch):
    src_p = os.path.join(T2, "realexam7", f"{patch}.npz")
    z = np.load(src_p, allow_pickle=False)
    D = {k: z[k] for k in z.files}
    n = len(D["y"])
    J, ex = BP.load_meta(patch)
    ra0, dec0 = J["ra"], J["dec"]
    from astropy.io import fits
    from astropy.wcs import WCS
    for e in ex:
        try:
            with fits.open(e["path"]) as h:
                w = WCS(h["IMAGE"].header)
            e["lc"] = float(BP.lnlam_at(e, w, [ra0], [dec0])[0][0])
        except Exception:
            e["lc"] = np.nan
    cat = json.load(open(os.path.join(T2, "catalogs", f"{patch}.json")))
    G = label5.StarIndex([g for g in (cat.get("repo") or {}).get("gaia") or [] if g.get("ra") is not None])
    try:
        AST = visit_asteroids(patch, ex, ra0, dec0)
        ast_ok = True
    except Exception as e:
        t5.log("glitch_real7.log", f"{patch}: JPL failed {e}"); AST, ast_ok = {}, False
    flc = {}

    def flags(path):
        if path not in flc:
            try:
                flc[path] = label5.load_exposure(path)
            except Exception:
                flc[path] = None
        return flc[path]
    groups_c = {}
    y = D["y"].copy(); src = D["src"].copy()
    gtype = np.array([""] * n, dtype="<U24"); grule = np.array([""] * n, dtype="<U2")
    fl_frac = np.full(n, np.nan, np.float32); ast_near = np.zeros(n, bool); n_exp = np.zeros(n, np.int16)
    for i in range(n):
        ra, dec, kind = float(D["ra"][i]), float(D["dec"][i]), int(D["kind"][i])
        va, vb = [int(x) for x in str(D["pair"][i]).split("-")]
        for v in (va, vb):
            for (ar, ad, des, vm) in AST.get(v, []):
                if abs(ad - dec) < 0.004 and t5.sep(ra, dec, ar, ad) <= 12.3:
                    ast_near[i] = True; break
        if len(G.near(ra, dec, label5.STAR_R, label5.STAR_G)) or ast_near[i] or not ast_ok:
            continue
        if (va, vb) not in groups_c:
            groups_c[(va, vb)] = BP.matched_groups(ex, va, vb, ra0, dec0)[0]
        groups = groups_c[(va, vb)]
        vis = [vb] if kind == 1 else ([va] if kind == 2 else [va, vb])
        best_t, best_frac, nn = "", 0.0, 0
        for v in vis:
            vals = []
            for x in groups.get(v, []):
                f = flags(x["path"])
                if f is None:
                    continue
                val, inside = label5.core_flags(*f, ra, dec)
                if inside:
                    vals.append(val & t5.ARTEFACT_MASK)
            if not vals:
                continue
            frac = float(np.mean([v_ != 0 for v_ in vals]))
            nn += len(vals)
            if frac > best_frac:
                best_frac = frac
                cnt = {}
                for v_ in vals:
                    t_ = label5.glitch_type_of(v_)
                    if t_:
                        cnt[t_] = cnt.get(t_, 0) + 1
                best_t = max(cnt, key=cnt.get) if cnt else ""
        fl_frac[i] = best_frac; n_exp[i] = nn
        ga = best_t if best_frac >= 0.5 else ""
        gb = len(G.near(ra, dec, label5.BRIGHT_R, label5.BRIGHT_G)) > 0
        if ga or gb:
            y[i] = 0; src[i] = label5.SRC["glitch"]
            gtype[i] = ga if ga else "bright_star_residual"
            grule[i] = ("a" if ga else "") + ("b" if gb else "")
    conf = np.array([("high" if t_ else "") for t_ in gtype], dtype="<U4")      # majority-of-exposures rule: no chance-level types
    D.update(y=y, src=src, glitch_type=gtype, glitch_rule=grule, glitch_conf=conf, mode=np.array(["coadd"] * n), detector=np.zeros(n, np.int8),
             lbl_flag_frac=fl_frac, lbl_n_exposures=n_exp, ast_near=ast_near, asteroids_checked=np.array(ast_ok),
             group=np.array(patch))
    np.savez_compressed(os.path.join(OUT, f"{patch}.npz"), **D)
    c = {}
    for t_ in gtype[src == 50]:
        c[t_] = c.get(t_, 0) + 1
    return f"{patch}: {n} rows, {int((src == 50).sum())} glitch {c}, ast_near {int(ast_near.sum())}"


if __name__ == "__main__":
    names = sys.argv[1:] or sorted(os.path.basename(p)[:-4] for p in glob.glob(os.path.join(T2, "realexam7", "*.npz")))
    for p in names:
        if os.path.exists(os.path.join(OUT, f"{p}.npz")) and os.environ.get("OVERWRITE") != "1":
            continue
        try:
            print(run(p), flush=True)
        except Exception:
            import traceback
            print(p, "FAILED", traceback.format_exc()[-800:], flush=True)
