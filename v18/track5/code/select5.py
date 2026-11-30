"""Stage 2 for astexam8 (new frame pairs): pick asteroid fields per pair, choose a wavelength-matched partner exposure
(|d ln lambda| <= 0.012, website rule) shared between fields where possible (fewer JPL partner queries), download the
two single-exposure cut-outs (IRSA cut-out service), gather catalogues, write specs/<name>.json.
Adapted from track3/select3.py (same cut-out size/HDUs, catalogue queries, field jitter)."""
import csv
import io
import json
import math
import os
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor

import t5
from t5 import np
import plan3
import sia5
from astropy.io import fits
import warnings
warnings.filterwarnings("ignore")

PLAN = os.path.join(t5.HERE, "plan")
CUT = os.path.join(t5.HERE, "cutouts"); os.makedirs(CUT, exist_ok=True)
SPECS = os.path.join(t5.HERE, "specs"); os.makedirs(SPECS, exist_ok=True)
CAT_R_DEG = 0.25
MAXD = float(os.environ.get("MAX_DLNLAM", "0.012"))
MAX_SHORT = int(os.environ.get("MAX_SHORT", "14"))
MAX_LONG = int(os.environ.get("MAX_LONG", "8"))
VMAX_SHORT = float(os.environ.get("VMAX_SHORT", "18.3"))
VMAX_LONG = float(os.environ.get("VMAX_LONG", "17.0"))
VMAX_D4 = float(os.environ.get("VMAX_D4", "17.8"))          # astexam7: D4 recovered 3/5 at V 17-18, D5 4/49, D6 0/8
IRSA_CUT = "https://irsa.ipac.caltech.edu/ibe/cutout"
KEEP = ("IMAGE", "FLAGS", "VARIANCE", "WCS-WAVE")
SKY = {"D1": 1, "D4": 1, "D2": 2, "D5": 2, "D3": 3, "D6": 3}
_lock = threading.Lock()
USED = set()                       # (designation, band)
PARTNERS = {}                      # (obs_id, sky) -> n fields (old + new): reuse = fewer JPL queries


def cutout(row, ra, dec, out):
    if os.path.exists(out):
        return True
    params = {"path": row["url"].split("/ibe/data/")[-1], "center": f"{ra},{dec}", "size": "0.1625"}
    try:
        r = t5.get(IRSA_CUT, params=params, timeout=300, tries=6, backoff=15)
    except Exception as e:
        t5.log("outages.log", f"cutout {os.path.basename(out)}: {e}"); return False
    if "fits" not in r.headers.get("content-type", "") and not r.content[:6] == b"SIMPLE":
        t5.log("outages.log", f"cutout {os.path.basename(out)}: not FITS {r.text[:100]}"); return False
    with fits.open(io.BytesIO(r.content)) as f:
        if f["IMAGE"].data is None or min(f["IMAGE"].data.shape) < 90:
            return False
        hl = [fits.PrimaryHDU(header=f[0].header)] + [f[n].copy() for n in KEEP]
        fits.HDUList(hl).writeto(out + ".part.fits", overwrite=True)
    os.replace(out + ".part.fits", out)
    return True


def _cache_json(name):
    for base in (t5.CACHE, os.path.join(t5.T3, "cache")):
        p = os.path.join(base, name)
        if os.path.exists(p):
            return json.load(open(p))
    return None


def gaia_bulk(key, ra, dec, rad):
    c = _cache_json(f"gaia_{key}.json")
    if c is not None:
        return c
    q = (f"SELECT TOP 400000 source_id, ra, dec, pmra, pmdec, parallax, parallax_error, phot_g_mean_mag, "
         f"phot_bp_mean_mag, phot_rp_mean_mag, phot_variable_flag, ruwe, phot_g_n_obs, phot_g_mean_flux_over_error "
         f"FROM gaiadr3.gaia_source WHERE 1=CONTAINS(POINT('ICRS',ra,dec),CIRCLE('ICRS',{ra},{dec},{rad})) "
         f"ORDER BY phot_g_mean_mag ASC")
    text = None
    try:
        r = t5.get("https://gea.esac.esa.int/tap-server/tap/sync", data=dict(REQUEST="doQuery", LANG="ADQL", FORMAT="csv", QUERY=q),
                   timeout=900, tries=2, backoff=20)
        if r.text.startswith("source_id"):
            text = r.text
    except Exception as e:
        t5.log("outages.log", f"gaia ESA {key}: {e}")
    if text is None:            # ESA archive down -> the same Gaia DR3 table at IRSA
        q2 = q.replace("gaiadr3.gaia_source", "gaia_dr3_source")
        r = t5.get("https://irsa.ipac.caltech.edu/TAP/sync", data=dict(LANG="ADQL", FORMAT="csv", QUERY=q2),
                   timeout=900, tries=5, backoff=20)
        text = r.text
    rows = []
    for d in csv.DictReader(io.StringIO(text)):
        f = lambda k, dflt=None: (float(d[k]) if d.get(k) not in (None, "", "null") else dflt)
        rows.append({"ra": f("ra"), "dec": f("dec"), "pm_ra": f("pmra", 0.0), "pm_de": f("pmdec", 0.0),
                     "gmag": f("phot_g_mean_mag", 99.0), "source_id": d["source_id"], "parallax": f("parallax"),
                     "parallax_error": f("parallax_error"), "bpmag": f("phot_bp_mean_mag"), "rpmag": f("phot_rp_mean_mag"),
                     "var_flag": d.get("phot_variable_flag") or None, "ruwe": f("ruwe"),
                     "_nobs": f("phot_g_n_obs"), "_foe": f("phot_g_mean_flux_over_error")})
    if len(rows) < 10:
        raise RuntimeError(f"gaia {key}: {len(rows)} rows: {text[:200]}")
    t5.jdump(rows, os.path.join(t5.CACHE, f"gaia_{key}.json"))
    return rows


def gaia_constancy(rows):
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


def _vsx_one(ra, dec, rad):
    for host in ("https://vizier.cfa.harvard.edu", "https://vizier.cds.unistra.fr", "https://vizier.cfa.harvard.edu"):
        try:
            r = t5.get(host + "/viz-bin/asu-tsv", params={"-source": "B/vsx/vsx", "-c": f"{ra} {dec}", "-c.rd": rad,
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
            return rows
        except Exception as e:
            t5.log("outages.log", f"vsx {host}: {e}")
    raise RuntimeError("VSX unavailable")


def vsx_bulk(key, ra, dec, rad):
    c = _cache_json(f"vsx_{key}.json")
    if c is not None:
        return c
    try:
        rows = _vsx_one(ra, dec, rad)
    except Exception:
        rows, seen = [], set()
        n = int(math.ceil(rad))
        for iy in range(-n, n + 1):
            for ix in range(-n, n + 1):
                d = dec + iy
                r_ = (ra + ix / max(math.cos(math.radians(dec)), 0.2)) % 360
                if t5.sep(ra, dec, r_, d) / 3600 > rad + 0.8:
                    continue
                for q in _vsx_one(r_, d, 0.75):
                    k = (round(q["ra"], 5), round(q["dec"], 5))
                    if k not in seen:
                        seen.add(k); rows.append(q)
    t5.jdump(rows, os.path.join(t5.CACHE, f"vsx_{key}.json"))
    return rows


def wise_bulk(key, ra, dec, rad):
    c = _cache_json(f"wise_{key}.json")
    if c is not None:
        return c
    import step1_ingest
    rows = step1_ingest.query_irsa_tap_allwise(ra, dec, rad, limit=2000000, strict=True)
    rows.sort(key=lambda r: r["w1"])
    t5.jdump(rows, os.path.join(t5.CACHE, f"wise_{key}.json"))
    return rows


def wise_field(name, ra, dec):
    """step1's AllWISE query for one field (radius CAT_R_DEG), sorted by W1 like the bulk version."""
    cp = os.path.join(t5.CACHE, "wise", f"{name}.json")
    if os.path.exists(cp):
        return json.load(open(cp))
    os.makedirs(os.path.dirname(cp), exist_ok=True)
    import step1_ingest
    rows = step1_ingest.query_irsa_tap_allwise(ra, dec, CAT_R_DEG, limit=200000, strict=True)
    rows.sort(key=lambda r: r["w1"])
    rows = within(rows, ra, dec, CAT_R_DEG, 50000)
    t5.jdump(rows, cp)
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


def numbered(des):
    s = str(des)
    return s.split(" ")[0].isdigit() and "(" in s


def is_long(band):
    return band[-2:] in ("D4", "D5", "D6")


def pick_fields(p, cands, rng):
    long_ = is_long(p["band"])
    vmax = (VMAX_D4 if p["band"].endswith("D4") else VMAX_LONG) if long_ else VMAX_SHORT
    nmax = MAX_LONG if long_ else MAX_SHORT
    chosen = [json.load(open(os.path.join(SPECS, f)))["target_ast"] for f in os.listdir(SPECS)
              if f.startswith(f"A8_{p['id']}_") and f.endswith(".json")]
    for q in sorted(cands, key=lambda q: (q["v_mag"] + rng.uniform(0, 0.8))):
        if len(chosen) >= nmax:
            break
        if q["v_mag"] > vmax or not numbered(q["designation"]):
            continue
        if not all(max(abs(dx), abs(dy)) >= 0.16 for dx, dy in (tangent_xy(q["ra"], q["dec"], c["ra"], c["dec"]) for c in chosen)):
            continue
        with _lock:
            k = (q["designation"], p["band"])
            if k in USED:
                continue
            USED.add(k)
        chosen.append(q)
    return chosen


def lvf_row(r):
    return {"s_region": "POLYGON ICRS " + " ".join(f"{x} {y}" for x, y in r["poly"]), "energy_bandpassname": r["band"]}


def do_pair(p, cands):
    from spherexlens.ingest import lvf
    pid = p["id"]
    rng = np.random.default_rng(int.from_bytes(pid.encode()[:8].ljust(8, b"0"), "little") % 2 ** 32)
    chosen = pick_fields(p, cands, rng)
    if not chosen:
        return f"{pid}: no fields"
    AB = json.load(open(os.path.join(PLAN, f"ast_{pid}.json")))
    skykey = p.get("sky", pid)
    ras = [c["ra"] for c in chosen]; decs = [c["dec"] for c in chosen]
    # catalogue region: the whole frame region of this sky (shared by the sibling pair)
    A = p["A"]
    ra0, dec0 = A["ra"], A["dec"]
    rad = max(t5.sep(ra0, dec0, r, d) for r, d in zip(ras, decs)) / 3600 + CAT_R_DEG + 0.02
    rad = max(1.0, math.ceil(rad * 4) / 4)
    rkey = f"{skykey}_{A['obs_id']}_r{rad:.2f}"
    gaia = gaia_bulk(rkey, ra0, dec0, rad)
    gconst = gaia_constancy(gaia)
    vsx = vsx_bulk(rkey, ra0, dec0, rad)
    gaia_clean = [{k: v for k, v in r.items() if not k.startswith("_")} for r in gaia]
    cell_locks = {}

    def wise_cell(cra, cdec):
        dx, dy = tangent_xy(cra, cdec, ra0, dec0)
        ix, iy = int(math.floor(dx)), int(math.floor(dy))
        with _lock:
            lk = cell_locks.setdefault((ix, iy), threading.Lock())
        with lk:
            cdec_c = dec0 + iy + 0.5
            cra_c = (ra0 + (ix + 0.5) / max(math.cos(math.radians(dec0)), 0.2)) % 360
            return wise_bulk(f"{rkey}_c{ix}_{iy}", cra_c, cdec_c, 0.75 + CAT_R_DEG + 0.02)

    # ---- pass 1: per field, target exposure + candidate partners
    info = {}

    def prep(q):
        jit = rng_j(q["designation"] + p["band"]).uniform(-1, 1, 2) * (1.0 / 60)
        cra = q["ra"] + jit[0] / math.cos(math.radians(q["dec"])); cdec = q["dec"] + jit[1]
        name = f"A8_{pid}_{q['designation'].split(' ')[0]}"
        side = q.get("side", "A")
        Tr = p[side]
        lamT = lvf.wavelength_um(lvf_row(Tr), cra, cdec)
        if not lamT:
            return
        try:
            rows = sia5.sia(round(cra, 4), round(cdec, 4))
        except Exception as e:
            t5.log("outages.log", f"sia {name}: {e}"); return
        cl = []
        for r in rows:
            if r["band"] != Tr["band"] or abs(r["t"] - Tr["t"]) < 30:
                continue
            lam = lvf.wavelength_um(lvf_row(r), cra, cdec)
            if lam and abs(math.log(lam / lamT)) <= MAXD:
                cl.append((abs(math.log(lam / lamT)), r, lam))
        if cl:
            info[name] = dict(q=q, cra=cra, cdec=cdec, side=side, Tr=Tr, lamT=lamT, cands=cl)
        else:
            t5.log("select.log", f"{name}: no partner within {MAXD}")
    with ThreadPoolExecutor(max_workers=int(os.environ.get("FIELD_THREADS", "3"))) as ex:
        list(ex.map(prep, chosen))
    # ---- greedy shared partner choice
    sky = SKY[p["band"][-2:]]
    remaining = set(info)
    pick = {}
    while remaining:
        cover = {}
        for n in remaining:
            for d, r, lam in info[n]["cands"]:
                cover.setdefault(r["obs_id"], []).append(n)
        best = max(cover, key=lambda o: (len(cover[o]) + (2 if PARTNERS.get((o, sky)) else 0), -min(
            d for n in cover[o] for d, r, _ in info[n]["cands"] if r["obs_id"] == o)))
        for n in cover[best]:
            d, r, lam = min((c for c in info[n]["cands"] if c[1]["obs_id"] == best), key=lambda c: c[0])
            pick[n] = (d, r, lam)
            remaining.discard(n)
        with _lock:
            PARTNERS[(best, sky)] = PARTNERS.get((best, sky), 0) + len(cover[best])

    # ---- pass 2: cut-outs + spec
    def one(name):
        if os.path.exists(os.path.join(SPECS, f"{name}.json")):
            return 1
        I = info[name]; dl, Pr, lamP = pick[name]
        q, cra, cdec, Tr, side = I["q"], I["cra"], I["cdec"], I["Tr"], I["side"]
        ct = os.path.join(CUT, f"{name}_T_{os.path.basename(Tr['key'])[:-5]}_cut.fits")
        cp_ = os.path.join(CUT, f"{name}_P_{os.path.basename(Pr['key'])[:-5]}_cut.fits")
        if not (cutout(Tr, cra, cdec, ct) and cutout(Pr, cra, cdec, cp_)):
            return 0
        try:
            wise = wise_field(name, cra, cdec)
        except Exception as e:
            t5.log("outages.log", f"wise cell {name}: {e}"); return 0
        eT, eP = (1, 2) if Tr["t"] < Pr["t"] else (2, 1)
        exps = [{"path": ct, "epoch": eT, "band": Tr["band"], "mjd": Tr["t"], "obs_id": Tr["obs_id"], "role": "target", "lam_um": I["lamT"]},
                {"path": cp_, "epoch": eP, "band": Pr["band"], "mjd": Pr["t"], "obs_id": Pr["obs_id"], "role": "partner", "lam_um": lamP}]
        cats = {"gaia": within(gaia_clean, cra, cdec, CAT_R_DEG, 50000), "wise": wise, "vsx": within(vsx, cra, cdec, CAT_R_DEG)}
        ast = {str(eT): within(AB[side], cra, cdec, 0.2), str(eP): []}
        ids = {r["source_id"] for r in cats["gaia"] if r["gmag"] < 17}
        spec = {"name": name, "ra": cra, "dec": cdec, "group": pid, "sky_group": p.get("sky", pid), "pair_kind": p.get("kind"),
                "lam": p["lam"], "band": Tr["band"], "target_ast": q, "side": side, "dlnlam": dl, "partner_asteroids_checked": False,
                "exposures": sorted(exps, key=lambda e: e["epoch"]), "catalogs": cats, "asteroids": ast,
                "gaia_const": {k: v for k, v in gconst.items() if k in ids}}
        t5.jdump(spec, os.path.join(SPECS, f"{name}.json"))
        return 1
    with ThreadPoolExecutor(max_workers=int(os.environ.get("FIELD_THREADS", "3"))) as ex:
        n = sum(ex.map(one, sorted(pick)))
    return f"{pid}: {len(cands)} candidates, {len(chosen)} chosen, {len(info)} with partner, {len(set(r['obs_id'] for _, r, _ in pick.values()))} partner exposures, {n} specs"


def candidates(p):
    AB = json.load(open(os.path.join(PLAN, f"ast_{p['id']}.json")))
    out = []
    for side in ("A", "B"):
        L = AB[side]; F = p[side]
        if not L:
            continue
        ras = np.array([q["ra"] for q in L]); decs = np.array([q["dec"] for q in L])
        ok = plan3.inside(F["poly"], ras, decs, F["ra"], F["dec"], 0.15)
        out += [dict(q, pair=p["id"], side=side) for q, o in zip(L, ok) if o and q.get("v_mag") is not None]
    return out


def main():
    pairs = json.load(open(os.path.join(PLAN, "framepairs5.json")))
    only = [a for a in sys.argv[1:]]
    for f in os.listdir(os.path.join(t5.T3, "specs2")):
        if f.endswith(".json"):
            s = json.load(open(os.path.join(t5.T3, "specs2", f)))
            USED.add((s["target_ast"]["designation"], s["band"]))
            P = [x for x in s["exposures"] if x["role"] == "partner"][0]
            PARTNERS[(P["obs_id"], SKY[s["band"][-2:]])] = PARTNERS.get((P["obs_id"], SKY[s["band"][-2:]]), 0) + 1
    for f in os.listdir(SPECS):
        if f.endswith(".json"):
            s = json.load(open(os.path.join(SPECS, f)))
            USED.add((s["target_ast"]["designation"], s["band"]))
    # short-detector pair of a sky first, then its long sibling (so the sibling reuses the chosen partners)
    groups = {}
    for p in pairs:
        if only and p["id"] not in only:
            continue
        groups.setdefault(p.get("sky", p["id"]), []).append(p)
    for g in groups.values():
        g.sort(key=lambda p: is_long(p["band"]))

    def run_group(ps):
        for p in ps:
            try:
                m = do_pair(p, candidates(p))
            except Exception:
                m = f"{p['id']}: FAILED {traceback.format_exc()[-600:]}"
            print(m, flush=True); t5.log("select.log", m)
    with ThreadPoolExecutor(max_workers=int(os.environ.get("THREADS", "3"))) as ex:
        list(ex.map(run_group, list(groups.values())))


if __name__ == "__main__":
    main()
