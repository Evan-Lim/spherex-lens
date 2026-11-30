"""Download QR3 (and any DR1 not in fullcache) exposures as 0.16 deg cut-outs via IRSA ibe/cutout into track4/cache/<patch>/.
Writes track4/cache/<patch>/rows.json = fullcache rows (abs paths) + new rows.  Resumable; 4 threads."""
import os, sys, json, time, glob
import requests
from concurrent.futures import ThreadPoolExecutor
T4 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FULL = os.path.join(r"C:/Users/User/spherex-ml", "v16", "sandbox_v16", "mlsandbox", "fullcache")
CACHE = os.path.join(T4, "cache")
L = json.load(open(os.path.join(T4, "sia", "listing.json")))
SIZE = 0.16

def get(job):
    patch, r = job
    d = os.path.join(CACHE, patch); os.makedirs(d, exist_ok=True)
    fn = os.path.join(d, os.path.basename(r["url"]).replace(".fits", "_cut.fits"))
    if os.path.exists(fn) and os.path.getsize(fn) > 10000:
        return patch, r, fn, "cached"
    params = {"path": r["url"].split("/ibe/data/")[-1], "center": f"{L[patch]['ra']},{L[patch]['dec']}", "size": str(SIZE)}
    last = ""
    for k in range(8):
        try:
            resp = requests.get("https://irsa.ipac.caltech.edu/ibe/cutout", params=params, timeout=(15, 300))
            if resp.status_code == 200 and "fits" in resp.headers.get("content-type", ""):
                open(fn + ".part", "wb").write(resp.content); os.replace(fn + ".part", fn)
                return patch, r, fn, "ok"
            last = f"{resp.status_code} {resp.text[:80]}"
            if resp.status_code in (400, 404):
                break
        except Exception as e:
            last = type(e).__name__
        time.sleep(5 * (k + 1))
    return patch, r, None, "failed " + last

if __name__ == "__main__":
    names = sys.argv[1:] or sorted(L)
    jobs = [(p, r) for p in names for r in L[p]["new"]]
    print("jobs", len(jobs), flush=True)
    got = {p: [] for p in names}; nfail = 0; t0 = time.time()
    with ThreadPoolExecutor(4) as ex:
        for i, (patch, r, fn, st) in enumerate(ex.map(get, jobs)):
            if fn:
                got[patch].append(dict(r, file=fn))
            else:
                nfail += 1; print("FAIL", patch, r["url"], st, flush=True)
            if i % 200 == 0:
                print(i, len(jobs), round(time.time() - t0), "s fails", nfail, flush=True)
    for p in names:
        J = json.load(open(os.path.join(FULL, p, "rows.json")))
        rows = [dict(r, file=os.path.join(FULL, p, r["file"]), coll="spherex_dr1") for r in J["rows"]]
        rows += [dict(file=r["file"], url=r["url"], obs_id=r["obs_id"], t_min=r["t_min"], band=r["band"], em_min=r["em_min"], em_max=r["em_max"], coll=r["coll"]) for r in got[p]]
        json.dump(dict(target=p, ra=J["ra"], dec=J["dec"], size_deg=SIZE, rows=rows), open(os.path.join(CACHE, p, "rows.json"), "w"), indent=0)
    print("DONE fails", nfail, flush=True)
