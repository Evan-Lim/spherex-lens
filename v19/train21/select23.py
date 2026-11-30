"""S8 (user-approved 2026-11-29): more SPHEREx fields where cand25 is weak -- real data only.

Weak metrics this round targets (cand25, see results/cand25.json and the S8 table): changes on normal stars 39%,
RR Lyrae 62%, young stars 43%, globular clusters 15%, blazars 1/2, groups with < 30 stars.
  rr3   0.14 deg cells with >= 2 Gaia DR3 RR Lyrae (I/358/vrrlyr, ptpG >= 0.3, <G> <= 17.5); then single ones   200
  eb    cells with >= 2 Gaia DR3 eclipsing binaries (I/358/veb, primary depth >= 0.3 mag)                      100
  cep   Gaia DR3 Cepheids (I/358/vcep, ptpG >= 0.3, <G> <= 16), one per cell is enough                          60
  yso3  cells with >= 3 Gaia DR3 classifier YSOs (I/358/vclassre Class=YSO)                                     150
  gc3   every remaining Harris globular cluster (VII/202), brightest first                                       <= 60
  blz2  Roma-BZCAT blazars (VII/274), R <= 17.5, |b| > 10, random order                                           60
Same rules as select22: <= ZONE_CAP per 15x15 deg zone, nothing within 8 deg of the LMC / 4 deg of the SMC / 0.3 deg of
any existing or chosen field (old Track-4 patches included).
LOCKED TEST: 20% of each new kind (seed 23) -> test23.json; train22 locks test22 + test23.  Never train or tune on them.
usage: select23.py [--write]"""
import collections, json, os, sys, time
import numpy as np, requests
from astropy.coordinates import SkyCoord
import astropy.units as u

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import select22 as S                                       # noqa: E402  (Taken, cells, zone, beta, gal_b, VIZ, SEL)

TARGET = {"rr3": 200, "eb": 100, "cep": 60, "yso3": 150, "gc3": 60, "blz2": 60}
MIN_N = {"rr3": 2, "eb": 2, "cep": 1, "yso3": 3}
ZONE_CAP = {"rr3": 4, "eb": 3, "cep": 3, "yso3": 4, "blz2": 3}
PREFIX = {"rr3": "R3", "eb": "EB", "cep": "CP", "yso3": "Y3", "gc3": "G3", "blz2": "BZ"}
CATS = {"rr3": ("I/358/vrrlyr", {"ptpG": ">=0.3", "Gmagavg": "<=17.5"}),
        "eb": ("I/358/veb", {"DepthGauss1": ">=0.3"}),
        "cep": ("I/358/vcep", {"ptpG": ">=0.3", "Gmagavg": "<=16"}),
        "yso3": ("I/358/vclassre", {"Class": "YSO"})}
RNG = np.random.default_rng(23)


def strip(kind, d0):
    fn = os.path.join(S.SEL, f"{kind}_{d0:+04d}.npy")
    if os.path.exists(fn):
        return np.load(fn)
    src, extra = CATS[kind]
    for k in range(8):
        try:
            t = requests.get(S.VIZ, params={"-source": src, "-out.max": "9999999", "-out": "RA_ICRS,DE_ICRS",
                                            "DE_ICRS": f"{d0}..{d0 + 2}", **extra}, timeout=900).text
            if "RA_ICRS" not in t:
                raise RuntimeError(t[:200])
            lines = [l for l in t.splitlines() if l and not l.startswith("#")][3:]
            a = np.array([[float(x) for x in l.split("\t")[:2]] for l in lines if l.strip()], float).reshape(-1, 2)
            np.save(fn, a)
            return a
        except Exception as e:
            print("retry", kind, d0, type(e).__name__, str(e)[:80], flush=True); time.sleep(15 * (k + 1))
    raise RuntimeError(f"{kind} strip {d0} failed")


def catalogue(kind):
    if kind == "yso3":                                     # same query as select22's yso2: reuse its cache
        return np.vstack([S.strip("yso2", d0) for d0 in range(-90, 90, 2)])
    return np.vstack([strip(kind, d0) for d0 in range(-90, 90, 2)])


def bzcat():
    fn = os.path.join(S.SEL, "bzcat_R17.5.json")
    if os.path.exists(fn):
        return json.load(open(fn))
    t = requests.get(S.VIZ, params={"-source": "VII/274/bzcat5", "-out.max": "99999", "-out": "Name,RAJ2000,DEJ2000,Rmag,Class",
                                    "Rmag": "<=17.5"}, timeout=600).text
    L = [l.split("\t") for l in t.splitlines() if l and not l.startswith("#")][3:]
    out = []
    for p in L:
        try:
            c = SkyCoord(p[1], p[2], unit=(u.hourangle, u.deg))
            out.append(dict(name=p[0].strip(), ra=float(c.ra.deg), dec=float(c.dec.deg), R=float(p[3]), cls=p[4].strip()))
        except (ValueError, IndexError):
            continue
    json.dump(out, open(fn, "w"))
    return out


def main():
    F = json.load(open(os.path.join(HERE, "fields21.json")))
    F = [f for f in F if f["kind"] not in TARGET]          # re-runnable
    old = list(json.load(open(r"C:/Users/User/spherex-ml/v18/track4/sia/listing.json")).values())
    T = S.Taken([(f["ra"], f["dec"]) for f in F] + [(o["ra"], o["dec"]) for o in old])
    new = []

    def add(kind, ra, dec, why):
        T.add(ra, dec)
        n = sum(x["kind"] == kind for x in new) + 1
        new.append(dict(name=f"{PREFIX[kind]}_{n:03d}", ra=round(ra, 6), dec=round(dec, 6), kind=kind, why=why,
                        beta=round(S.beta(ra, dec), 1), gal_b=round(S.gal_b(ra, dec), 1)))

    for kind in ("cep", "rr3", "eb", "yso3"):              # rarer kinds first
        a = catalogue(kind)
        if MIN_N[kind] == 1:                               # every source is a candidate centre, random order
            idx = np.arange(len(a)); RNG.shuffle(idx); cs = [(1, float(a[i, 0]), float(a[i, 1])) for i in idx]
        else:
            cs = S.cells(a)
        print(kind, "catalogue rows", len(a), "candidate centres", len(cs), flush=True)
        per_zone, got = {}, 0
        for n, ra, dec in cs:
            if got >= TARGET[kind] or n < MIN_N[kind]:
                break
            z = S.zone(ra, dec)
            if per_zone.get(z, 0) >= ZONE_CAP[kind] or not T.ok(ra, dec):
                continue
            per_zone[z] = per_zone.get(z, 0) + 1; got += 1
            add(kind, ra, dec, f"{n} Gaia DR3 {CATS[kind][0]} {CATS[kind][1]} in a {S.CELL} deg cell")
        if kind == "rr3" and got < TARGET[kind]:           # single bright RR Lyrae, random order
            idx = np.arange(len(a)); RNG.shuffle(idx)
            for i in idx:
                if got >= TARGET[kind]:
                    break
                ra, dec = float(a[i, 0]), float(a[i, 1]); z = S.zone(ra, dec)
                if per_zone.get(z, 0) >= ZONE_CAP[kind] + 2 or not T.ok(ra, dec):
                    continue
                per_zone[z] = per_zone.get(z, 0) + 1; got += 1
                add(kind, ra, dec, "single Gaia DR3 RR Lyrae (ptpG >= 0.3, <G> <= 17.5)")
        print(kind, "chosen", got, flush=True)
    # globular clusters: every remaining Harris cluster, brightest first
    H = json.load(open(os.path.join(HERE, "harris_gc.json")))
    used = {f["why"].split("globular cluster ")[1].split(" (")[0].split(" Vt")[0] for f in F if "globular cluster " in f.get("why", "")}
    used |= {"NGC 6656", "NGC 6121", "NGC 6809"}
    rows = []
    for r in H:
        try:
            vt = float(r[6]); c = SkyCoord(r[2], r[3], unit=(u.hourangle, u.deg))
        except ValueError:
            continue
        rows.append((vt, r, c))
    got = 0
    for vt, r, c in sorted(rows, key=lambda x: x[0]):
        if got >= TARGET["gc3"]:
            break
        if r[0] in used or not T.ok(c.ra.deg, c.dec.deg):
            continue
        got += 1
        add("gc3", float(c.ra.deg), float(c.dec.deg), f"globular cluster {r[0]}{' (' + r[1] + ')' if r[1] else ''} Vt={vt:.2f} (Harris VII/202)")
    print("gc3 chosen", got, flush=True)
    # blazars
    Bz = bzcat(); order = RNG.permutation(len(Bz)); per_zone, got = {}, 0
    for i in order:
        if got >= TARGET["blz2"]:
            break
        b = Bz[i]
        if abs(S.gal_b(b["ra"], b["dec"])) <= 10:
            continue
        z = S.zone(b["ra"], b["dec"])
        if per_zone.get(z, 0) >= ZONE_CAP["blz2"] or not T.ok(b["ra"], b["dec"]):
            continue
        per_zone[z] = per_zone.get(z, 0) + 1; got += 1
        add("blz2", b["ra"], b["dec"], f"{b['name']} {b['cls']} R={b['R']}")
    print("blz2 chosen", got, flush=True)
    test = []
    for kind in TARGET:
        names = [x["name"] for x in new if x["kind"] == kind]
        RNG.shuffle(names)
        test += sorted(names[:int(round(0.2 * len(names)))])
    print("new fields", len(new), dict(collections.Counter(x["kind"] for x in new)), "locked test", len(test))
    print("|b|<10:", sum(abs(x["gal_b"]) < 10 for x in new), " |beta|>50:", sum(abs(x["beta"]) > 50 for x in new))
    if "--write" in sys.argv:
        import shutil
        shutil.copy(os.path.join(HERE, "fields21.json"), os.path.join(HERE, "fields21_before_s8.json"))
        json.dump(F + new, open(os.path.join(HERE, "fields21.json"), "w"), indent=1)
        json.dump(dict(test=sorted(test), note="S8 locked test fields (select23.py, seed 23): never train or tune on these"),
                  open(os.path.join(HERE, "test23.json"), "w"), indent=1)
        print("fields21.json now", len(F + new), "fields; test23.json", len(test))


if __name__ == "__main__":
    main()
