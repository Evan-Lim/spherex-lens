"""Label catalogues for the new v19 fields: track2/catalogs.py unchanged (repo-format Gaia via IRSA, VSX + ASAS-SN
via the CfA VizieR mirror, AllWISE var_flg via IRSA), pointed at train21/cache and train21/catalogs.
The one change: Gaia DR3 variability classes (gvari) came from the ESA Gaia archive, which now answers with a web
page; they are taken from the same table's VizieR copy (I/358/vclassre: source, class, position) instead.
usage: cat21.py [field ...]"""
import json, os, sys, time
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, r"C:/Users/User/spherex-ml/v17/track2")
import catalogs as C                          # noqa: E402

_tap = C.tap


def _tap_no_esa(url, q, tries=4):
    if url == C.GAIA_TAP:                     # answers with a web page: fail at once, gvari comes from VizieR below
        raise RuntimeError("ESA Gaia archive TAP unavailable")
    return _tap(url, q, tries)


C.tap = _tap_no_esa
C.FULL = os.path.join(HERE, "cache")
C.OUT = os.path.join(HERE, "catalogs")
os.makedirs(C.OUT, exist_ok=True)


def gvari_vizier(ra, dec, rmin):
    for k in range(5):
        try:
            t = requests.get(C.VIZ, params={"-source": "I/358/vclassre", "-c": f"{ra} {dec}", "-c.rm": rmin, "-out.max": "99999",
                                            "-out": "Source,Class,RA_ICRS,DE_ICRS"}, timeout=300).text
            lines = [l for l in t.splitlines() if l and not l.startswith("#")]
            if not lines:
                return []
            hdr = [h.strip() for h in lines[0].split("\t")]
            rows = [dict(zip(hdr, [v.strip() for v in l.split("\t")])) for l in lines[3:]]
            return [dict(source_id=r["Source"], cls=r["Class"], score=float("nan"), ra=C.fnum(r["RA_ICRS"]),
                         dec=C.fnum(r["DE_ICRS"]), gmag=float("nan")) for r in rows]
        except Exception:
            time.sleep(5 * (k + 1))
    raise RuntimeError("vizier vclassre failed")


def one(name):
    p, r = C.one(name)
    fn = os.path.join(C.OUT, f"{name}.json")
    J = json.load(open(fn))
    if J["status"].get("gvari") != "ok":
        try:
            J["gvari"] = gvari_vizier(J["ra"], J["dec"], C.R_ARCMIN); J["status"]["gvari"] = "ok (vizier I/358/vclassre)"
        except Exception as e:
            J["status"]["gvari"] = f"failed {e}"
        json.dump(J, open(fn, "w"))
    return name, {k: len(J.get(k) or []) for k in ("vsx", "asassn", "gvari", "wvar")} | \
        {"repo": {k: len(v) for k, v in (J.get("repo") or {}).items()}, "status": J["status"]}


if __name__ == "__main__":
    names = sys.argv[1:] or sorted(d for d in os.listdir(C.FULL) if os.path.exists(os.path.join(C.FULL, d, "rows.json")))
    for n in names:
        try:
            print(*one(n), flush=True)
        except Exception as e:
            print(n, "FAILED", type(e).__name__, e, flush=True)
