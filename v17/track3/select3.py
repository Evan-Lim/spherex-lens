"""
Stage 2: per frame pair -> download both full frames (NASA AWS copy), pick non-overlapping asteroid
fields (faint first), cut 95x95 cut-outs like IRSA's cut-out service, gather catalogues, write specs/.
"""
import json
import math
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import t3common as T
from t3common import np
from astropy.io import fits
from astropy.wcs import WCS
import warnings
warnings.filterwarnings("ignore")

PLAN = os.path.join(T.HERE, "plan")
FR = os.path.join(T.HERE, "frames"); os.makedirs(FR, exist_ok=True)
CUT = os.path.join(T.HERE, "cutouts"); os.makedirs(CUT, exist_ok=True)
SPECS = os.path.join(T.HERE, "specs2"); os.makedirs(SPECS, exist_ok=True)   # v2: wavelength-matched partner
S3 = "https://nasa-irsa-spherex.s3.us-east-1.amazonaws.com/"
HALF = 47                       # 95 x 95 SPHEREx pixels, like the v16 cut-outs
CAT_R_DEG = 0.25                # step1 catalogue radius (15')
MAX_FIELDS_PER_PAIR = int(os.environ.get("MAX_FIELDS_PER_PAIR", "70"))
_lock = threading.Lock()


IRSA_CUT = "https://irsa.ipac.caltech.edu/ibe/cutout"
KEEP = ("IMAGE", "FLAGS", "VARIANCE", "WCS-WAVE")   # same HDU set as the v16 exam cut-outs


def cutout(row, ra, dec, out):
    """IRSA cut-out service, stripped to the v16 exam's HDU set."""
    if os.path.exists(out):
        return True
    params = {"path": row["url"].split("/ibe/data/")[-1], "center": f"{ra},{dec}", "size": "0.1625"}
    try:
        r = T.get(IRSA_CUT, params=params, timeout=300, tries=6, backoff=15)
    except Exception as e:
        T.log("outages.log", f"cutout {os.path.basename(out)}: {e}"); return False
    if "fits" not in r.headers.get("content-type", "") and not r.content[:6] == b"SIMPLE":
        T.log("outages.log", f"cutout {os.path.basename(out)}: not FITS {r.text[:100]}"); return False
    import io
    with fits.open(io.BytesIO(r.content)) as f:
        if f["IMAGE"].data is None or min(f["IMAGE"].data.shape) < 90:
            return False
        hl = [fits.PrimaryHDU(header=f[0].header)] + [f[n].copy() for n in KEEP]
        fits.HDUList(hl).writeto(out + ".part.fits", overwrite=True)
    os.replace(out + ".part.fits", out)
    return True


def gaia_bulk(pid, ra, dec, rad):
    cp = os.path.join(T.CACHE, f"gaia_{pid}.json")
    if os.path.exists(cp):
        return json.load(open(cp))
    q = (f"SELECT TOP 400000 source_id, ra, dec, pmra, pmdec, parallax, parallax_error, phot_g_mean_mag, "
         f"phot_bp_mean_mag, phot_rp_mean_mag, phot_variable_flag, ruwe, phot_g_n_obs, phot_g_mean_flux_over_error "
         f"FROM gaiadr3.gaia_source WHERE 1=CONTAINS(POINT('ICRS',ra,dec),CIRCLE('ICRS',{ra},{dec},{rad})) "
         f"ORDER BY phot_g_mean_mag ASC")
    r = T.get("https://gea.esac.esa.int/tap-server/tap/sync", data=dict(REQUEST="doQuery", LANG="ADQL", FORMAT="csv", QUERY=q),
              timeout=900, tries=5, backoff=20)
    import csv, io
    rows = []
    for d in csv.DictReader(io.StringIO(r.text)):
        f = lambda k, dflt=None: (float(d[k]) if d.get(k) not in (None, "", "null") else dflt)
        rows.append({"ra": f("ra"), "dec": f("dec"), "pm_ra": f("pmra", 0.0), "pm_de": f("pmdec", 0.0),
                     "gmag": f("phot_g_mean_mag", 99.0), "source_id": d["source_id"], "parallax": f("parallax"),
                     "parallax_error": f("parallax_error"), "bpmag": f("phot_bp_mean_mag"), "rpmag": f("phot_rp_mean_mag"),
                     "var_flag": d.get("phot_variable_flag") or None, "ruwe": f("ruwe"),
                     "_nobs": f("phot_g_n_obs"), "_foe": f("phot_g_mean_flux_over_error")})
    T.jdump(rows, cp)
    return rows


def gaia_constancy(rows):
    """A = sqrt(n_obs)/(flux/err) ~ per-transit scatter; ratio to the median A of stars within 0.25 mag."""
    g = np.array([r["gmag"] for r in rows]); A = np.array([math.sqrt(r["_nobs"]) / r["_foe"]
                                                          if r.get("_nobs") and r.get("_foe") else np.nan for r in rows])
    out = {}
    sel = np.where((g < 17.5) & np.isfinite(A))[0]
    for i in sel:
        if g[i] >= 17:
            continue
        m = sel[np.abs(g[sel] - g[i]) < 0.25]
        med = np.nanmedian(A[m]) if len(m) >= 10 else np.nan
        out[rows[i]["source_id"]] = [float(A[i]), float(A[i] / med) if med > 0 else float("nan")]
    return out


def vsx_bulk(pid, ra, dec, rad):
    cp = os.path.join(T.CACHE, f"vsx_{pid}.json")
    if os.path.exists(cp):
        return json.load(open(cp))
    try:
        return _vsx_one(cp, ra, dec, rad)
    except Exception:
        pass
    # tile fallback: 0.8 deg cones on a 1 deg grid
    rows, seen = [], set()
    n = int(math.ceil(rad))
    for iy in range(-n, n + 1):
        for ix in range(-n, n + 1):
            d = dec + iy
            r_ = (ra + ix / max(math.cos(math.radians(dec)), 0.2)) % 360
            if T.sep(ra, dec, r_, d) / 3600 > rad + 0.8:
                continue
            for q in _vsx_one(None, r_, d, 0.75):
                k = (round(q["ra"], 5), round(q["dec"], 5))
                if k not in seen:
                    seen.add(k); rows.append(q)
    T.jdump(rows, cp)
    return rows


def _vsx_one(cp, ra, dec, rad):
    rows = None
    for host in ("https://vizier.cfa.harvard.edu", "https://vizier.cfa.harvard.edu", "https://vizier.cds.unistra.fr"):
        try:
            r = T.get(host + "/viz-bin/asu-tsv", params={"-source": "B/vsx/vsx", "-c": f"{ra} {dec}", "-c.rd": rad,
                                                         "-out.max": "999999", "-out": "RAJ2000,DEJ2000,Name,Type,OID,max,min,Period"},
                      timeout=120, tries=2, backoff=10)
            if "RAJ2000" not in r.text:
                continue
            rows = []
            lines = [l for l in r.text.splitlines() if l and not l.startswith("#")]
            for l in lines[3:]:
                p = l.split("\t")
                try:
                    rows.append({"ra": float(p[0]), "dec": float(p[1]), "name": p[2].strip(), "type": p[3].strip(),
                                 "oid": int(p[4]) if p[4].strip() else None,
                                 "max": float(p[5]) if p[5].strip() else None, "min": float(p[6]) if p[6].strip() else None,
                                 "period_d": float(p[7]) if len(p) > 7 and p[7].strip() else None})
                except ValueError:
                    continue
            break
        except Exception as e:
            T.log("outages.log", f"vsx {host}: {e}")
    if rows is None:
        raise RuntimeError("VSX unavailable")
    if cp:
        T.jdump(rows, cp)
    return rows


def wise_field(name, ra, dec):
    cp = os.path.join(T.CACHE, "wise", f"{name}.json"); os.makedirs(os.path.dirname(cp), exist_ok=True)
    if os.path.exists(cp):
        return json.load(open(cp))
    import step1_ingest
    rows = step1_ingest.query_irsa_tap_allwise(ra, dec, CAT_R_DEG, strict=True)
    T.jdump(rows, cp)
    return rows


def wise_bulk(key, ra, dec, rad):
    """step1's AllWISE query (same columns and row format) for the whole set of fields of a pair."""
    cp = os.path.join(T.CACHE, f"wise_{key}.json")
    if os.path.exists(cp):
        return json.load(open(cp))
    import step1_ingest
    rows = step1_ingest.query_irsa_tap_allwise(ra, dec, rad, limit=2000000, strict=True)
    rows.sort(key=lambda r: r["w1"])
    T.jdump(rows, cp)
    return rows


def within(rows, ra, dec, rad_deg, limit=None):
    c = math.cos(math.radians(dec))
    out = [r for r in rows if abs(r["dec"] - dec) < rad_deg and
           math.hypot(((r["ra"] - ra + 180) % 360 - 180) * c, r["dec"] - dec) < rad_deg]
    return out[:limit] if limit else out


def rng_j(key):
    import hashlib
    return np.random.default_rng(int(hashlib.md5(key.encode()).hexdigest()[:8], 16))


def tangent_xy(ra, dec, ra0, dec0):
    c = math.cos(math.radians(dec0))
    return (((ra - ra0 + 180) % 360 - 180) * c, dec - dec0)


USED = set()


def existing(pid):
    out = []
    for f in os.listdir(SPECS):
        if f.startswith(f"A7_{pid}_") and f.endswith(".json"):
            q = json.load(open(os.path.join(SPECS, f)))["target_ast"]
            out.append(q)
    return out


FAINT_PER_PAIR = int(os.environ.get("FAINT_PER_PAIR", "4"))


def pick_fields(cands, rng, pid=None):
    """Detectable first (single-exposure depth ~V 18.5), then the 18.5-19.5 threshold zone, then a few faint."""
    pri = lambda q: (0 if q["v_mag"] < 18.3 else (1 if q["v_mag"] < 18.9 else 2), rng.random())
    chosen = existing(pid) if pid else []
    with _lock:
        USED.update(q["designation"] for q in chosen)
    n_faint = sum(1 for q in chosen if q["v_mag"] >= 18.9)
    n_t1 = sum(1 for q in chosen if 18.3 <= q["v_mag"] < 18.9)
    T1 = int(os.environ.get("TIER1_PER_PAIR", "6"))
    if pid and pid.split("_")[1][:2] in ("D4", "D5", "D6"):
        T1 = int(os.environ.get("TIER1_LONG", "6"))   # asteroids are faint at 2.4-5 um
    for q in sorted(cands, key=pri):
        if len(chosen) >= MAX_FIELDS_PER_PAIR:
            break
        if q["v_mag"] >= 18.9 and n_faint >= FAINT_PER_PAIR:
            continue
        if 18.3 <= q["v_mag"] < 18.9 and n_t1 >= T1:
            continue
        if not str(q["designation"]).split(" ")[0].isdigit() or "(" not in q["designation"]:
            continue                                   # numbered objects only (well-determined orbits)
        ok = all(max(abs(dx), abs(dy)) >= 0.16 for dx, dy in
                 (tangent_xy(q["ra"], q["dec"], c["ra"], c["dec"]) for c in chosen))
        if not ok:
            continue
        with _lock:
            if q["designation"] in USED:
                continue
            USED.add(q["designation"])
        chosen.append(q)
        n_faint += q["v_mag"] >= 18.9
        n_t1 += 18.3 <= q["v_mag"] < 18.9
    return chosen


def do_pair(p, cands):
    pid = p["id"]
    rng = np.random.default_rng(abs(hash(pid)) % 2 ** 32)
    mine = [c for c in cands if c["pair"] == pid]
    chosen = pick_fields(mine, rng, pid)
    if not chosen:
        return f"{pid}: no fields"
    AB = json.load(open(os.path.join(PLAN, f"ast_{pid}.json")))
    ras = [c["ra"] for c in chosen]; decs = [c["dec"] for c in chosen]
    ra0 = float(np.degrees(np.arctan2(np.mean(np.sin(np.radians(ras))), np.mean(np.cos(np.radians(ras))))) % 360)
    dec0 = float(np.mean(decs))
    rad = max(T.sep(ra0, dec0, r, d) for r, d in zip(ras, decs)) / 3600 + CAT_R_DEG + 0.02
    rkey = f"{pid}_r{rad:.2f}"
    gaia = gaia_bulk(rkey, ra0, dec0, rad)
    gconst = gaia_constancy(gaia)
    vsx = vsx_bulk(rkey, ra0, dec0, rad)
    cell_locks = {}

    def wise_cell(cra, cdec):
        dx, dy = tangent_xy(cra, cdec, ra0, dec0)
        ix, iy = int(math.floor(dx)), int(math.floor(dy))
        with _lock:
            lk = cell_locks.setdefault((ix, iy), threading.Lock())
        with lk:
            cdec_c = dec0 + iy + 0.5
            cra_c = (ra0 + (ix + 0.5) / max(math.cos(math.radians(dec0)), 0.2)) % 360
            return wise_bulk(f"{pid}_c{ix}_{iy}", cra_c, cdec_c, 0.75 + CAT_R_DEG + 0.02)
    gaia_clean = [{k: v for k, v in r.items() if not k.startswith("_")} for r in gaia]
    eA, eB = (1, 2) if p["A"]["t"] < p["B"]["t"] else (2, 1)

    from spherexlens.ingest import lvf
    import plan3
    MAXD = float(os.environ.get("MAX_DLNLAM", "0.025"))

    def lvf_row(r):
        return {"s_region": "POLYGON ICRS " + " ".join(f"{x} {y}" for x, y in r["poly"]), "energy_bandpassname": r["band"]}

    def one(q):
        jit = rng_j(q["designation"]).uniform(-1, 1, 2) * (1.0 / 60)   # up to 1' so the asteroid is not always centred
        cra = q["ra"] + jit[0] / math.cos(math.radians(q["dec"])); cdec = q["dec"] + jit[1]
        name = f"A7_{pid}_{q['designation'].split(' ')[0]}"
        if os.path.exists(os.path.join(SPECS, f"{name}.json")):
            return 1
        side = q.get("side", "A")
        Tr = p[side]                                   # the exposure the asteroid is in
        lamT = lvf.wavelength_um(lvf_row(Tr), cra, cdec)
        if not lamT:
            T.log("select.log", f"{name}: no target wavelength"); return 0
        try:
            rows = plan3.sia(round(cra, 4), round(cdec, 4))
        except Exception as e:
            T.log("outages.log", f"sia {name}: {e}"); return 0
        best = None
        for r in rows:
            if r["band"] != Tr["band"] or abs(r["t"] - Tr["t"]) < 30:
                continue
            lam = lvf.wavelength_um(lvf_row(r), cra, cdec)
            if not lam:
                continue
            d = abs(math.log(lam / lamT))
            if best is None or d < best[0]:
                best = (d, r, lam)
        if best is None or best[0] > MAXD:
            T.log("select.log", f"{name}: no wavelength-matched partner (best {None if best is None else round(best[0], 4)})")
            return 0
        dl, Pr, lamP = best
        ct = os.path.join(CUT, f"{name}_T_{os.path.basename(Tr['key'])[:-5]}_cut.fits")
        cp_ = os.path.join(CUT, f"{name}_P_{os.path.basename(Pr['key'])[:-5]}_cut.fits")
        if not (cutout(Tr, cra, cdec, ct) and cutout(Pr, cra, cdec, cp_)):
            return 0
        try:
            wise = within(wise_cell(cra, cdec), cra, cdec, CAT_R_DEG, 50000)
        except Exception as e:
            T.log("outages.log", f"wise cell {name}: {e}"); return 0
        eT, eP = (1, 2) if Tr["t"] < Pr["t"] else (2, 1)
        exps = [{"path": ct, "epoch": eT, "band": Tr["band"], "mjd": Tr["t"], "obs_id": Tr["obs_id"], "role": "target", "lam_um": lamT},
                {"path": cp_, "epoch": eP, "band": Pr["band"], "mjd": Pr["t"], "obs_id": Pr["obs_id"], "role": "partner", "lam_um": lamP}]
        cats = {"gaia": within(gaia_clean, cra, cdec, CAT_R_DEG, 50000), "wise": wise, "vsx": within(vsx, cra, cdec, CAT_R_DEG)}
        ast = {str(eT): within(AB[side], cra, cdec, 0.2), str(eP): []}
        ids = {r["source_id"] for r in cats["gaia"] if r["gmag"] < 17}
        spec = {"name": name, "ra": cra, "dec": cdec, "group": pid, "lam": p["lam"], "band": Tr["band"], "target_ast": q,
                "side": side, "dlnlam": dl, "partner_asteroids_checked": False,
                "exposures": sorted(exps, key=lambda e: e["epoch"]), "catalogs": cats, "asteroids": ast,
                "gaia_const": {k: v for k, v in gconst.items() if k in ids}}
        T.jdump(spec, os.path.join(SPECS, f"{name}.json"))
        return 1
    with ThreadPoolExecutor(max_workers=int(os.environ.get("FIELD_THREADS", "4"))) as ex:
        n = sum(ex.map(one, chosen))
    return f"{pid}: {len(mine)} candidates, {len(chosen)} chosen, {n} specs"


def main():
    pairs = json.load(open(os.path.join(PLAN, "framepairs.json")))
    import plan3
    cands = []
    for p in pairs:
        ap = os.path.join(PLAN, f"ast_{p['id']}.json")
        if not os.path.exists(ap):
            continue
        AB = json.load(open(ap)); A, B = p["A"], p["B"]
        for side in ("A", "B"):
            L = AB[side]
            if not L:
                continue
            ras = np.array([q["ra"] for q in L]); decs = np.array([q["dec"] for q in L])
            ok = plan3.inside(A["poly"], ras, decs, A["ra"], A["dec"], 0.15) & plan3.inside(B["poly"], ras, decs, A["ra"], A["dec"], 0.15)
            cands += [dict(q, pair=p["id"], side=side) for q, o in zip(L, ok) if o and q.get("v_mag") is not None and q["v_mag"] <= 20.5]
    only = sys.argv[1:]
    todo, seen_obs = [], set()
    for p in pairs:
        if only and p["id"] not in only or not os.path.exists(os.path.join(PLAN, f"ast_{p['id']}.json")):
            continue
        if p["A"]["obs_id"] in seen_obs:          # sibling detector of the same exposure: same asteroids, same moment
            continue
        seen_obs.add(p["A"]["obs_id"]); todo.append(p)
    for f in os.listdir(SPECS):                  # global de-duplication across runs
        if f.endswith(".json"):
            USED.add(json.load(open(os.path.join(SPECS, f)))["target_ast"]["designation"])
    groups = {}
    for p in todo:
        groups.setdefault(p["id"], []).append(p)

    def run_group(ps):
        msgs = []
        for p in ps:
            m = _safe(p, cands); print(m, flush=True); T.log("select.log", m); msgs.append(m)
        return msgs
    with ThreadPoolExecutor(max_workers=int(os.environ.get("THREADS", "6"))) as ex:
        list(ex.map(run_group, list(groups.values())))


def _safe(p, cands):
    import traceback
    try:
        return do_pair(p, cands)
    except Exception:
        return f"{p['id']}: FAILED {traceback.format_exc()[-800:]}"


if __name__ == "__main__":
    main()
