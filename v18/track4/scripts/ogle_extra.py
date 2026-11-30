"""Bulge OGLE-IV eclipsing/ellipsoidal binaries inside the bulge-area patches (Track 6's v0 table lacks them).
Positions from track6/ogle/raw/ogle4/blg/ecl/ident.dat (read-only); parameters (P, epoch, depths) fetched as HTTP byte
ranges of OCVS blg/ecl/ecl.dat + ell.dat (fixed 74-byte lines) -> track4/ogle/ogle_extra_stars.csv (track6 column names)."""
import os, json, csv, glob, re, time
import numpy as np, requests
from concurrent.futures import ThreadPoolExecutor
T4 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = r"C:/Users/User/spherex-ml"   # spherex-ml root (track4 now lives in v18/)
IDENT = os.path.join(ROOT, "v18", "track6", "ogle", "raw", "ogle4", "blg", "ecl", "ident.dat")
FULL = os.path.join(ROOT, "v16", "sandbox_v16", "mlsandbox", "fullcache")
URL = "https://www.astrouw.edu.pl/ogle/ogle4/OCVS/blg/ecl/"
PATCHES = ["Baades_Window", "Bulge_East", "Bulge_North", "Bulge_Plaut", "Bulge_South", "Bulge_West", "SgrA_star", "Ophiuchus_Plane",
           "M22", "M4", "M55", "Lagoon_M8"]
LL = 74
S = requests.Session()


def sex(ra, dec):
    h, m, s = [float(x) for x in ra.split(":")]; sg = -1 if dec.strip().startswith("-") else 1
    d, mm, ss = [abs(float(x)) for x in dec.split(":")]
    return 15 * (h + m / 60 + s / 3600), sg * (d + mm / 60 + ss / 3600)


def fetch_line(fname, idnum, ident):
    for guess in (idnum - 1, idnum - 2, idnum):
        a = max(0, guess - 3) * LL
        for k in range(6):
            try:
                r = S.get(URL + fname, headers={"Range": f"bytes={a}-{a + 8 * LL - 1}"}, timeout=60)
                if r.status_code == 206:
                    break
            except Exception:
                pass
            time.sleep(2 + 3 * k)
        for line in r.text.splitlines():
            if line.startswith(ident + " "):
                return line
    return None


if __name__ == "__main__":
    cen = {p: json.load(open(os.path.join(FULL, p, "rows.json"))) for p in PATCHES}
    sel = []
    for line in open(IDENT):
        f = line.split()
        if len(f) < 4:
            continue
        ra, dec = sex(f[2], f[3])
        for p, J in cen.items():
            c0 = np.cos(np.radians(J["dec"]))
            if abs(((ra - J["ra"] + 180) % 360 - 180) * c0) < 0.08 and abs(dec - J["dec"]) < 0.08:
                sel.append((p, f[0], f[1], ra, dec))
    print("in patches", len(sel), flush=True)

    local = {}
    for fname in ("ecl.dat", "ell.dat"):
        lp = os.path.join(T4, "ogle", "blg_ecl_" + fname)
        if os.path.exists(lp):
            for line in open(lp):
                local[line[:19].strip()] = line.rstrip()
    print("local lines", len(local), flush=True)

    def one(t):
        p, ident, typ, ra, dec = t
        if ident in local:
            return t, local[ident]
        fname = "ell.dat" if "-ELL-" in ident else "ecl.dat"
        line = fetch_line(fname, int(ident.split("-")[-1]), ident)
        return t, line
    out = []
    with ThreadPoolExecutor(8) as ex:
        for (p, ident, typ, ra, dec), line in ex.map(one, sel):
            if not line:
                print("missing", ident, flush=True); continue
            I, V, P, T0, d1, d2 = (line[21:27], line[28:34], line[35:47], line[49:61], line[63:68], line[69:74])
            num = lambda x: float(x) if x.strip() and not set(x.strip()) <= {"-"} else ""
            T0 = num(T0); T0 = T0 - 2450000 if T0 != "" and T0 > 2400000 else T0
            out.append(dict(ident=ident, ra=ra, dec=dec, I_mean=num(I), V_mean=num(V), period=num(P), period_err="", epoch=T0, I_amp="",
                            depth1=num(d1), depth2=num(d2), ogle_type=("ELL" if "-ELL-" in ident else f"ECL-{typ}"), unified_class="eclipsing",
                            patch=p, survey="ogle4", field="blg", catalog="ecl", in_square=True))
    fn = os.path.join(T4, "ogle", "ogle_extra_stars.csv")
    with open(fn + ".part", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
    os.replace(fn + ".part", fn)
    print("written", len(out), flush=True)
