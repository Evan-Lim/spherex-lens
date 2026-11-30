"""Choose new SPHEREx fields for v19 training (data-centric plan A1/A2, report audit21 section 7).

Goal: real changing stars OUTSIDE the LMC, spread over the whole sky (so sky position stops predicting
"changing"), of more than one kind, plus the steady stars that share their cut-outs.

  lpv     Gaia DR3 long-period variables (VizieR I/358/vlpv), G amplitude >= 0.35 mag, G 13-17.5: random sky
          points evenly spread over |ecliptic latitude| bins, each field centred on one LPV
  yso     Gaia DR3 classifier YSOs (I/358/vclassre) around 12 young-star regions: the 0.12 deg cell with most YSOs
  blazar  Roma-BZCAT (VII/274) BL Lac / FSRQ blazars with R <= 16.5 (galaxy-dominated BL Lacs vary little: skipped)
  nep     cells within 3.5 deg of the north ecliptic pole with the most Gaia variables (LMC-like visit coverage)

All queries go to the CfA VizieR mirror (the ESA Gaia archive TAP now returns a web page; CDS TAP times out).
Excluded: within 8 deg of the LMC, 4 deg of the SMC, 0.3 deg of an existing patch.
Output: train21/fields21.json  [{name, ra, dec, kind, why, beta, gal_b}]
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import json, os, time
import numpy as np, requests
from astropy.coordinates import SkyCoord, GeocentricTrueEcliptic
import astropy.units as u

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # experiments/ -> train21/
VIZ = "https://vizier.cfa.harvard.edu/viz-bin/asu-tsv"
OLD = json.load(open(r"C:/Users/User/spherex-ml/v18/track4/sia/listing.json"))
RNG = np.random.default_rng(21)
YSO_REGIONS = {"NGC1333": (52.29, 31.31), "IC348": (56.13, 32.16), "Taurus_L1495": (64.55, 28.25), "NGC2264": (100.24, 9.89),
               "MonR2": (91.95, -6.38), "NGC2068": (86.69, 0.07), "L1641": (84.8, -7.2), "Serpens": (277.46, 1.25),
               "CrA": (285.47, -36.95), "Lupus3": (242.55, -39.05), "IC5146": (328.38, 47.27), "NGC7129": (325.77, 66.12),
               "ChaI": (167.0, -77.4), "CepOB3": (343.6, 62.5)}


def viz(source, params, tries=5):
    p = {"-source": source, "-out.max": "99999"}; p.update(params)
    for k in range(tries):
        try:
            t = requests.get(VIZ, params=p, timeout=300).text
            lines = [l for l in t.splitlines() if l and not l.startswith("#")]
            if not lines:
                return []
            hdr = [h.strip() for h in lines[0].split("\t")]
            return [dict(zip(hdr, [v.strip() for v in l.split("\t")])) for l in lines[3:]]
        except Exception as e:
            print("viz retry", source, k, type(e).__name__, flush=True); time.sleep(5 * (k + 1))
    raise RuntimeError(f"vizier {source} failed")


def fnum(x):
    try:
        return float(x)
    except Exception:
        return np.nan


def sep(ra1, dec1, ra2, dec2):
    return SkyCoord(ra1 * u.deg, dec1 * u.deg).separation(SkyCoord(ra2 * u.deg, dec2 * u.deg)).deg


def allowed(ra, dec, chosen):
    if sep(ra, dec, 80.89, -69.76) < 8 or sep(ra, dec, 13.19, -72.83) < 4:
        return False
    return all(sep(ra, dec, v["ra"], v["dec"]) >= 0.3 for v in list(OLD.values()) + chosen)


def ecl_beta(ra, dec):
    return SkyCoord(ra * u.deg, dec * u.deg).transform_to(GeocentricTrueEcliptic()).lat.deg


def gmag(source):
    r = viz("I/355/gaiadr3", {"Source": source, "-out": "Source,Gmag,BP-RP"})
    return (fnum(r[0]["Gmag"]), fnum(r[0]["BP-RP"])) if r else (np.nan, np.nan)


def best_cell(rows, cell=0.12, weight=None):
    """Centre of the 0.12 deg cell holding the most (weighted) rows."""
    if not rows:
        return None
    ra = np.array([fnum(r["RA_ICRS"]) for r in rows]); de = np.array([fnum(r["DE_ICRS"]) for r in rows])
    w = np.ones(len(rows)) if weight is None else np.array(weight, float)
    d0 = np.nanmedian(de); c0 = np.cos(np.radians(d0))
    ix = np.floor((ra * c0) / cell).astype(int); iy = np.floor(de / cell).astype(int)
    cnt = {}
    for a, b, ww in zip(ix, iy, w):
        cnt[(a, b)] = cnt.get((a, b), 0) + ww
    order = sorted(cnt, key=lambda k: -cnt[k])
    return [(float(np.mean(ra[(ix == a) & (iy == b)])), float(np.mean(de[(ix == a) & (iy == b)])), cnt[(a, b)]) for a, b in order]


def main():
    out = []
    # ---------------- LPVs, all sky, even over |beta|
    bins = [(0, 15), (15, 30), (30, 50), (50, 70), (70, 90)]
    for lo, hi in bins:
        k = tries = 0
        while k < 8 and tries < 120:
            tries += 1
            sb = RNG.uniform(np.sin(np.radians(lo)), np.sin(np.radians(hi)))
            beta = np.degrees(np.arcsin(sb)) * RNG.choice([-1, 1]); lam = RNG.uniform(0, 360)
            c = SkyCoord(lon=lam * u.deg, lat=beta * u.deg, frame=GeocentricTrueEcliptic()).icrs
            if not allowed(c.ra.deg, c.dec.deg, out):
                continue
            rows = viz("I/358/vlpv", {"-c": f"{c.ra.deg} {c.dec.deg}", "-c.rm": "60", "Amp": ">=0.35",
                                      "-out": "Source,Freq,Amp,RA_ICRS,DE_ICRS"})
            RNG.shuffle(rows)
            for r in rows[:6]:
                ra, de = fnum(r["RA_ICRS"]), fnum(r["DE_ICRS"])
                if not allowed(ra, de, out) or not (lo <= abs(ecl_beta(ra, de)) < hi + 0.01):
                    continue
                g, br = gmag(r["Source"])
                if not (13 <= g <= 17.5):
                    continue
                k += 1
                P = 1 / fnum(r["Freq"]) if fnum(r["Freq"]) > 0 else np.nan
                out.append(dict(name=f"LPV_{sum(o['kind'] == 'lpv' for o in out) + 1:02d}", ra=ra, dec=de, kind="lpv",
                                why=f"Gaia DR3 {r['Source']} LPV G={g:.1f} BP-RP={br:.1f} amp={fnum(r['Amp']):.2f} P={P:.0f}d"))
                print(out[-1]["name"], out[-1]["why"], flush=True)
                break
        print("lpv bin", (lo, hi), k, "after", tries, "cones", flush=True)
    # ---------------- YSO regions
    k = 0
    for reg, (ra0, de0) in YSO_REGIONS.items():
        if k >= 10:
            break
        rows = viz("I/358/vclassre", {"-c": f"{ra0} {de0}", "-c.rm": "40", "Class": "YSO", "-out": "Source,Class,RA_ICRS,DE_ICRS"})
        cells = best_cell(rows) or []
        for ra, de, n in cells[:3]:
            if allowed(ra, de, out):
                k += 1
                out.append(dict(name=f"YSO_{k:02d}", ra=ra, dec=de, kind="yso", why=f"{reg}: {int(n)} Gaia DR3 YSOs in a 0.12 deg cell"))
                print(out[-1]["name"], out[-1]["why"], flush=True)
                break
    # ---------------- blazars
    bz = [r for r in viz("VII/274/bzcat5", {"Rmag": "<16.5", "-out": "Name,RAJ2000,DEJ2000,Class,Rmag"})
          if r.get("Class", "").startswith(("BL Lac", "QSO RLoud flat")) and "galaxy" not in r.get("Class", "")]
    print("blazar candidates", len(bz), flush=True)
    RNG.shuffle(bz); k = 0
    for r in bz:
        try:
            c = SkyCoord(r["RAJ2000"], r["DEJ2000"], unit=(u.hourangle, u.deg))
        except Exception:
            continue
        if k >= 8 or not allowed(c.ra.deg, c.dec.deg, out):
            continue
        k += 1
        out.append(dict(name=f"BLZ_{k:02d}", ra=c.ra.deg, dec=c.dec.deg, kind="blazar", why=f"{r['Name']} {r['Class']} R={r['Rmag']}"))
        print(out[-1]["name"], out[-1]["why"], flush=True)
    # ---------------- north ecliptic pole: LPVs weigh 5, other classified variables 1
    nep = SkyCoord(lon=0 * u.deg, lat=90 * u.deg, frame=GeocentricTrueEcliptic()).icrs
    cl = viz("I/358/vclassre", {"-c": f"{nep.ra.deg} {nep.dec.deg}", "-c.rm": "210", "-out": "Source,Class,RA_ICRS,DE_ICRS"})
    lp = {r["Source"] for r in viz("I/358/vlpv", {"-c": f"{nep.ra.deg} {nep.dec.deg}", "-c.rm": "210", "-out": "Source,RA_ICRS,DE_ICRS"})}
    print("NEP classified variables", len(cl), "LPVs", len(lp), flush=True)
    k = 0
    for ra, de, n in best_cell(cl, weight=[5 if r["Source"] in lp else 1 for r in cl]) or []:
        if k >= 4 or not allowed(ra, de, out) or any(o["kind"] == "nep" and sep(ra, de, o["ra"], o["dec"]) < 0.5 for o in out):
            continue
        k += 1
        out.append(dict(name=f"NEP_{k:02d}", ra=ra, dec=de, kind="nep",
                        why=f"weighted {n:.0f} Gaia DR3 variables in a 0.12 deg cell, {sep(ra, de, nep.ra.deg, nep.dec.deg):.1f} deg from the NEP"))
        print(out[-1]["name"], out[-1]["why"], flush=True)
    for o in out:
        o["beta"] = round(float(ecl_beta(o["ra"], o["dec"])), 1)
        o["gal_b"] = round(float(SkyCoord(o["ra"] * u.deg, o["dec"] * u.deg).galactic.b.deg), 1)
    json.dump(out, open(os.path.join(HERE, "fields21.json"), "w"), indent=1)
    for o in out:
        print(f"{o['name']:8s} {o['ra']:9.4f} {o['dec']:+9.4f} beta={o['beta']:+6.1f} b={o['gal_b']:+6.1f}  {o['why']}")
    print(len(out), "fields")


if __name__ == "__main__":
    main()
