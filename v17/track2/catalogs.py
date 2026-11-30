"""Fetch and cache label catalogues for every patch (Track 2, realexam7).

Per patch -> catalogs/<patch>.json with
  repo   : {"gaia","wise","vsx"} in the repo's own row format (step1_ingest.download_catalogs, 8')
  gvari  : Gaia DR3 vari_classifier_result rows {source_id, best_class_name, best_class_score}
  vsx    : VSX rows from the CfA VizieR mirror {name, ra, dec, type, max, min, period_d}
  asassn : ASAS-SN II/366 rows {name, ra, dec, type, amp, period}
  wvar   : AllWISE var_flg per source {ra, dec, w1, var_flg}
  status : per source ok/failed
Run:  python catalogs.py [patch ...]
"""
import io, json, os, sys, time, glob, csv
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(r"C:/Users/User/spherex-ml", "v16", "repo_v16")
FULL = os.path.join(r"C:/Users/User/spherex-ml", "v16", "sandbox_v16", "mlsandbox", "fullcache")
OUT = os.path.join(HERE, "catalogs")
sys.path.insert(0, REPO)
os.makedirs(OUT, exist_ok=True)
VIZ = "https://vizier.cfa.harvard.edu/viz-bin/asu-tsv"
GAIA_TAP = "https://gea.esac.esa.int/tap-server/tap/sync"
IRSA_TAP = "https://irsa.ipac.caltech.edu/TAP/sync"
R_ARCMIN = 8.0


def viz(source, ra, dec, cols, rmin=R_ARCMIN, tries=5):
    p = {"-source": source, "-c": f"{ra} {dec}", "-c.rm": rmin, "-out.max": "999999", "-out": cols}
    for k in range(tries):
        try:
            t = requests.get(VIZ, params=p, timeout=180).text
        except Exception:
            time.sleep(3 + 3 * k); continue
        lines = [l for l in t.splitlines() if l and not l.startswith("#")]
        if lines and lines[0].split("\t")[0].strip() == cols.split(",")[0]:
            hdr = [h.strip() for h in lines[0].split("\t")]
            return [dict(zip(hdr, [v.strip() for v in l.split("\t")])) for l in lines[3:]]
        if "No table found" in t or ("#INFO" in t and "Error" not in t and not lines):
            return []
        time.sleep(3 + 3 * k)
    raise RuntimeError(f"vizier {source} failed")


def fnum(s):
    try:
        return float(str(s).strip().lstrip("<>(").split()[0])
    except Exception:
        return None


def tap(url, q, tries=4):
    for k in range(tries):
        try:
            r = requests.post(url, data=dict(REQUEST="doQuery", LANG="ADQL", FORMAT="csv", QUERY=q), timeout=300)
            if r.status_code == 200 and not r.text.lstrip().startswith("<"):
                return list(csv.DictReader(io.StringIO(r.text)))
        except Exception:
            pass
        time.sleep(5 + 5 * k)
    raise RuntimeError("tap failed")


def one(patch):
    out_path = os.path.join(OUT, f"{patch}.json")
    if os.path.exists(out_path):
        return patch, "cached"
    J = json.load(open(os.path.join(FULL, patch, "rows.json")))
    ra, dec = J["ra"], J["dec"]
    res = {"patch": patch, "ra": ra, "dec": dec, "radius_arcmin": R_ARCMIN, "status": {}}
    # repo-format gaia/wise/vsx (parity with v16 ctx catalogues)
    try:
        import step1_ingest as S1
        cats, st = S1.download_catalogs_with_status(ra, dec, radius_arcmin=R_ARCMIN)
        res["repo"] = cats; res["status"]["repo"] = st
    except Exception as e:
        res["repo"] = {}; res["status"]["repo"] = f"failed {e}"
    # VSX (mirror)
    try:
        rows = viz("B/vsx/vsx", ra, dec, "Name,RAJ2000,DEJ2000,Type,max,min,Period")
        res["vsx"] = [dict(name=r["Name"], ra=fnum(r["RAJ2000"]), dec=fnum(r["DEJ2000"]), type=r["Type"],
                           max=fnum(r["max"]), min=fnum(r["min"]), period_d=fnum(r["Period"])) for r in rows]
        res["status"]["vsx"] = "ok"
    except Exception as e:
        res["vsx"] = []; res["status"]["vsx"] = f"failed {e}"
    # ASAS-SN
    try:
        rows = viz("II/366/catv2021", ra, dec, "ID,RAJ2000,DEJ2000,Type,Amp,Per,Vmag")
        res["asassn"] = [dict(name=r["ID"], ra=fnum(r["RAJ2000"]), dec=fnum(r["DEJ2000"]), type=r["Type"],
                              amp=fnum(r["Amp"]), period_d=fnum(r["Per"]), vmag=fnum(r["Vmag"])) for r in rows]
        res["status"]["asassn"] = "ok"
    except Exception as e:
        res["asassn"] = []; res["status"]["asassn"] = f"failed {e}"
    # Gaia DR3 variability classes
    try:
        q = f"""SELECT v.source_id, v.best_class_name, v.best_class_score, g.ra, g.dec, g.phot_g_mean_mag
        FROM gaiadr3.vari_classifier_result AS v JOIN gaiadr3.gaia_source AS g ON g.source_id=v.source_id
        WHERE 1=CONTAINS(POINT('ICRS',g.ra,g.dec),CIRCLE('ICRS',{ra},{dec},{R_ARCMIN / 60}))"""
        res["gvari"] = [dict(source_id=r["source_id"], cls=r["best_class_name"], score=fnum(r["best_class_score"]),
                             ra=fnum(r["ra"]), dec=fnum(r["dec"]), gmag=fnum(r["phot_g_mean_mag"])) for r in tap(GAIA_TAP, q)]
        res["status"]["gvari"] = "ok"
    except Exception as e:
        res["gvari"] = []; res["status"]["gvari"] = f"failed {e}"
    # AllWISE var_flg (infrared variability indicator, W1..W4 digits 0-9; >=7 likely variable)
    try:
        q = f"""SELECT ra, dec, w1mpro, var_flg FROM allwise_p3as_psd
        WHERE CONTAINS(POINT('ICRS',ra,dec),CIRCLE('ICRS',{ra},{dec},{R_ARCMIN / 60}))=1 AND w1mpro < 15"""
        res["wvar"] = [dict(ra=fnum(r["ra"]), dec=fnum(r["dec"]), w1=fnum(r["w1mpro"]), var_flg=r["var_flg"]) for r in tap(IRSA_TAP, q)]
        res["status"]["wvar"] = "ok"
    except Exception as e:
        res["wvar"] = []; res["status"]["wvar"] = f"failed {e}"
    json.dump(res, open(out_path, "w"))
    return patch, {k: (len(res.get(k) or []) if k != "repo" else {kk: len(vv) for kk, vv in res["repo"].items()}) for k in ("repo", "vsx", "asassn", "gvari", "wvar")} | {"status": res["status"]}


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor
    names = sys.argv[1:] or sorted(os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(FULL, "*", "rows.json")))
    with ThreadPoolExecutor(3) as ex:
        for p, r in ex.map(one, names):
            print(p, r, flush=True)
