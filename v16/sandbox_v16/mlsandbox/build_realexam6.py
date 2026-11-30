"""Real exam v6: the brightness change is measured at THE SAME WAVELENGTH in both epochs,
using every SPHEREx exposure of the field (fullcache/, ~200 per field) instead of the one
exposure per detector the pipeline stacks.  The model never sees this measurement.
  ratio  = median over wavelength-matched exposure pairs of fB / fA   (specphot.py)
  fc     = ratio / ratio_ordinary - 1, scatter from ordinary stars of similar brightness
  variable: catalogued variable (Gaia VARIABLE within 6" or big-amplitude VSX with a Gaia
            counterpart) AND >= 3 matched pairs AND |fc| >= 10 % AND |fc| >= 3 x scatter
  steady  : ordinary Gaia star within 4" AND >= 3 matched pairs AND |fc| < 3 %
  blends  : strict mode requires the star to give >= 50 % of the Gaia flux in its aperture
Asteroids need V <= 20.5 (SPHEREx depth).  Writes realexam6_k/ (or realexam6p_k with PROBABLE=1)."""
import json, os, sys
os.environ["CTXFEAT"] = "1"; os.environ["COLFEAT"] = "1";
if os.environ.get("MATCHED") == "1": os.environ["OUTSUF"] = "_m"
os.environ.setdefault("AST_VMAX", "20.5")
import run_exam_slow3 as RS
import matched  # noqa  (active only with MATCHED=1)
import colpatch  # noqa
R = RS.R
from build_realexam3 import sep, BIG, np, harness
import specphot as SP
PROB = os.environ.get("PROBABLE") == "1"
R.OUT = R.OUT.replace("realexam3", "realexam6p" if PROB else "realexam6")
_orig = R.label_detections
STATS = []
FULL = os.path.join(R.SB, "fullcache")


def visits(t):
    d = os.path.join(FULL, t); J = json.load(open(os.path.join(d, "rows.json")))
    rows = [r for r in J["rows"] if os.path.exists(os.path.join(d, r["file"]))]
    rows.sort(key=lambda r: r["t_min"])
    groups, cur = [], []
    for r in rows:
        if cur and r["t_min"] - cur[-1]["t_min"] > 20: groups.append(cur); cur = []
        cur.append(r)
    if cur: groups.append(cur)
    return [(float(np.mean([r["t_min"] for r in g])), [os.path.join(d, r["file"]) for r in g]) for g in groups]


def label_detections(field, ctx, dets):
    out, st = _orig(field, ctx, dets)
    keep = {i: v for i, v in out.items() if v in ("asteroid", "gaia_pm")}
    t = field["target"]
    if not os.path.exists(os.path.join(FULL, t, "rows.json")):
        STATS.append((t, "no fullcache")); return keep, st
    ea, eb = ctx["epoch_order"]
    V = visits(t)
    def vis(mjd): return int(np.argmin([abs(m - mjd) for m, _ in V])) if mjd else None
    va, vb = vis(field["epoch_mjd"].get(ea)), vis(field["epoch_mjd"].get(eb))
    if va is None or vb is None or va == vb:
        STATS.append((t, ea, eb, "visits not separable")); return keep, st
    pf = {"exposures": [{"path": p, "epoch": "A"} for p in V[va][1]] + [{"path": p, "epoch": "B"} for p in V[vb][1]]}
    from catalog_tools import propagate_catalogs
    cats = propagate_catalogs(field["catalogs"], field["epoch_mjd"].get(eb))
    gaia = cats.get("gaia") or []; vsx = cats.get("vsx") or []
    G = np.array([[s["ra"], s["dec"], s.get("gmag") or 99, str(s.get("var_flag") or "").upper() == "VARIABLE"] for s in gaia], float)
    c0 = np.cos(np.radians(field["dec"]))
    from scipy.spatial import cKDTree
    tree = cKDTree(np.c_[G[:, 0] * c0, G[:, 1]]); gfl = 10 ** (-0.4 * (G[:, 2] - 15))
    def dominance(j):
        nb = tree.query_ball_point([G[j, 0] * c0, G[j, 1]], 12.4 / 3600)
        return gfl[j] / gfl[nb].sum()
    # candidates
    cand = {}
    for i, d in enumerate(dets):
        if i in keep or d.get("ra") is None: continue
        ra, dec = d["ra"], d["dec"]
        dist = np.hypot((G[:, 0] - ra) * np.cos(np.radians(dec)), G[:, 1] - dec) * 3600
        gv = np.where((G[:, 3] == 1) & (dist <= 6))[0]
        if len(gv): cand[i] = (gv[np.argmin(G[gv, 2])], "gaia_var"); continue
        hit = None
        for s in vsx:
            if sep(ra, dec, s["ra"], s["dec"]) <= 10 and str(s.get("type") or "").upper().rstrip(":").split("+")[0].split("|")[0] in BIG:
                dv = np.hypot((G[:, 0] - s["ra"]) * np.cos(np.radians(dec)), G[:, 1] - s["dec"]) * 3600
                k = np.where((dv <= 3) & (dist <= 6))[0]
                if len(k): hit = (k[np.argmin(G[k, 2])], "vsx"); break
        if hit: cand[i] = hit; continue
        near = np.where(dist <= 4)[0]
        if len(near) and not any(sep(ra, dec, s["ra"], s["dec"]) <= 15 for s in vsx) and not ((G[:, 3] == 1) & (dist <= 6)).any():
            cand[i] = (near[np.argmin(G[near, 2])], "steady_star")
    # ordinary ensemble (bright, dominant, not variable, not near VSX)
    rcen = np.hypot((G[:, 0] - field["ra"]) * c0, G[:, 1] - field["dec"]) * 60          # arcmin
    ordi = [j for j in np.where((G[:, 3] == 0) & (G[:, 2] < 17) & (rcen < 4.2))[0]]
    rng = np.random.default_rng(0); rng.shuffle(ordi)
    ordi = [j for j in ordi[:3000] if dominance(j) >= 0.5][:600]
    js = sorted(set(ordi) | {j for j, _ in cand.values()})
    S = SP.samples(pf, ("A", "B"), G[js, 0], G[js, 1])
    rat, nm = SP.ratios(S, "A", "B", len(js))
    # flux level per star (median A flux)
    fA = np.nanmedian(np.array([f for _, _, f, _ in S["A"]]), 0) if S["A"] else np.full(len(js), np.nan)
    pos = {j: k for k, j in enumerate(js)}
    o = np.array([pos[j] for j in ordi]); o = o[np.isfinite(rat[o]) & (nm[o] >= 3)]
    if len(o) < 30:
        STATS.append((t, ea, eb, "few ordinary", len(o))); return keep, st
    zp = float(np.median(rat[o])); fco = rat[o] / zp - 1
    gsc = 1.4826 * float(np.median(np.abs(fco - np.median(fco))))
    n_lab = {"gaia_var": 0, "vsx": 0, "steady_star": 0, "few_matches": 0, "blended": 0, "not_sig": 0}
    for i, (j, src) in cand.items():
        k = pos[j]
        if not np.isfinite(rat[k]) or nm[k] < 3: n_lab["few_matches"] += 1; continue
        if not PROB and dominance(j) < 0.5: n_lab["blended"] += 1; continue
        fc = rat[k] / zp - 1
        sim = np.abs(np.log(np.clip(fA[o], 1e-9, None) / max(fA[k], 1e-9))) < np.log(3)
        sc = max(0.01, 1.4826 * float(np.median(np.abs(fco[sim] - np.median(fco[sim]))))) if sim.sum() >= 15 else gsc
        dets[i]["frac_change"] = fc
        if src == "steady_star":
            if abs(fc) < 0.03: keep[i] = "steady_star"; n_lab["steady_star"] += 1
        elif abs(fc) >= 0.10 and abs(fc) >= 3 * sc:
            keep[i] = src; n_lab[src] += 1
        else: n_lab["not_sig"] += 1
    STATS.append((t, ea, eb, f"visits {va}->{vb}", f"ordinary {len(o)} zp {zp:.3f} scatter {gsc:.3f}", n_lab))
    return keep, st


R.label_detections = label_detections

if __name__ == "__main__":
    names = sys.argv[1:] or sorted(f for f in os.listdir(FULL) if os.path.exists(os.path.join(FULL, f, "rows.json")))
    outdir = R.OUT.rstrip("\/") + os.environ.get("OUTSUF", "_k")
    for n in names:
        if os.path.exists(os.path.join(outdir, f"{n}.npz")): print(n, "exists", flush=True); continue
        try: print(R.build_field(n, 7000 + sum(map(ord, n)) % 1000), flush=True)
        except Exception:
            import traceback; print(n, "FAILED", traceback.format_exc(), flush=True)
    for s in STATS: print("STAT", *s, flush=True)
