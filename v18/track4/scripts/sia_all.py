"""Query IRSA SIA2 (spherex_dr1 + spherex_qr3, point query) for all 42 patches; cache XML; compare with fullcache.
Writes track4/sia/<patch>_<coll>.xml, track4/sia/listing.json (rows per patch), track4/visits_before_after.csv"""
import os, sys, json, time, glob, collections, csv
import xml.etree.ElementTree as ET
import requests
T4 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FULL = os.path.join(r"C:/Users/User/spherex-ml", "v16", "sandbox_v16", "mlsandbox", "fullcache")
SIA = os.path.join(T4, "sia")
NS = "{http://www.ivoa.net/xml/VOTable/v1.3}"
COLLS = ("spherex_dr1", "spherex_qr3")
GAP = 20.0

def parse(b):
    root = ET.fromstring(b)
    for info in root.iter(NS + "INFO"):
        if info.get("name") == "QUERY_STATUS" and info.get("value") != "OK":
            raise RuntimeError(info.text)
    f = [x.get("name") for x in root.iter(NS + "FIELD")]
    return [dict(zip(f, [(td.text or "").strip() for td in tr.findall(NS + "TD")])) for tr in root.iter(NS + "TR")]

def query(patch, ra, dec, coll):
    fn = os.path.join(SIA, f"{patch}_{coll}.xml")
    if os.path.exists(fn):
        return parse(open(fn, "rb").read())
    for k in range(8):
        try:
            r = requests.get("https://irsa.ipac.caltech.edu/SIA", params={"POS": f"CIRCLE {ra} {dec} 0.001", "COLLECTION": coll}, timeout=(15, 150))
            r.raise_for_status()
            rows = parse(r.content)
            open(fn, "wb").write(r.content)
            return rows
        except Exception as e:
            print(patch, coll, "retry", k, type(e).__name__, flush=True)
            time.sleep(10 * (k + 1))
    raise RuntimeError(f"SIA failed {patch} {coll}")

def visits(mjds):
    mjds = sorted(mjds); out = []
    for t in mjds:
        if not out or t - out[-1][-1] > GAP:
            out.append([t])
        else:
            out[-1].append(t)
    return out

def one(patch):
    J = json.load(open(os.path.join(FULL, patch, "rows.json")))
    res = {}
    for c in COLLS:
        res[c] = [r for r in query(patch, J["ra"], J["dec"], c) if r.get("dataproduct_type") == "image" and r["access_url"].endswith(".fits")]
    return patch, J, res

if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor
    names = sorted(os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(FULL, "*", "rows.json")))
    listing = {}; csvrows = []
    with ThreadPoolExecutor(3) as ex:
        for patch, J, res in ex.map(one, names):
            have = {os.path.basename(r["url"]) for r in J["rows"] if os.path.exists(os.path.join(FULL, patch, r["file"]))}
            allr = res["spherex_dr1"] + res["spherex_qr3"]
            new = [r for r in allr if os.path.basename(r["access_url"]) not in have]
            # fullcache obs_id/det keys (version may differ)
            key = lambda u: "_".join(os.path.basename(u).split("_")[1:5])
            havek = {key(r["url"]) for r in J["rows"]}
            newk = [r for r in allr if key(r["access_url"]) not in havek]
            vb = visits([r["t_min"] for r in J["rows"]])
            va = visits([float(r["t_min"]) for r in allr] + [])
            listing[patch] = dict(ra=J["ra"], dec=J["dec"], n_full=len(J["rows"]), n_dr1=len(res["spherex_dr1"]), n_qr3=len(res["spherex_qr3"]),
                                  n_new_file=len(new), n_new_key=len(newk),
                                  new=[dict(url=r["access_url"], obs_id=r["obs_id"], t_min=float(r["t_min"]), band=r["energy_bandpassname"],
                                            em_min=float(r["em_min"]), em_max=float(r["em_max"]), coll=r["obs_collection"], s_region=r["s_region"]) for r in newk])
            csvrows.append(dict(patch=patch, exposures_before=len(J["rows"]), visits_before=len(vb),
                                visits_before_ge15=sum(len(v) >= 15 for v in vb),
                                visit_sizes_before="/".join(str(len(v)) for v in vb),
                                dr1_rows=len(res["spherex_dr1"]), qr3_rows=len(res["spherex_qr3"]), new_exposures=len(newk),
                                exposures_after=len(allr), visits_after=len(va), visits_after_ge15=sum(len(v) >= 15 for v in va),
                                visit_sizes_after="/".join(str(len(v)) for v in va),
                                visit_mjd_after="/".join(f"{v[0]:.0f}" for v in va)))
            print(csvrows[-1], flush=True)
    json.dump(listing, open(os.path.join(SIA, "listing.json"), "w"))
    with open(os.path.join(T4, "visits_before_after_sia.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(csvrows[0])); w.writeheader(); w.writerows(csvrows)
