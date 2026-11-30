"""IRSA SIA2 point query (POS=CIRCLE ra dec 0.001), same parsing as track3/plan3.sia; cache in track5/cache,
Track 3's cache read first (read-only)."""
import json
import os

import t5
from astropy.io.votable import parse_single_table


def sia(ra, dec):
    name = f"sia_{ra:.4f}_{dec:.4f}.xml"
    cp = os.path.join(t5.T3, "cache", name)
    if not os.path.exists(cp):
        cp = os.path.join(t5.CACHE, "sia", name)
        os.makedirs(os.path.dirname(cp), exist_ok=True)
        if not os.path.exists(cp):
            r = t5.get("https://irsa.ipac.caltech.edu/SIA", params={
                "POS": f"CIRCLE {ra} {dec} 0.001", "COLLECTION": "spherex_dr1", "RESPONSEFORMAT": "VOTable"},
                timeout=180, tries=8, backoff=15)
            open(cp + ".part", "wb").write(r.content)
            os.replace(cp + ".part", cp)
    t = parse_single_table(cp).to_table(use_names_over_ids=True)
    rows = []
    for r in t:
        if str(r["dataproduct_subtype"]) != "science":
            continue
        reg = [float(v) for v in str(r["s_region"]).split()[2:]]
        key = json.loads(str(r["cloud_access"]))["aws"]["key"]
        rows.append({"obs_id": str(r["obs_id"]), "band": str(r["energy_bandpassname"]), "t": float(r["t_min"] + r["t_max"]) / 2,
                     "ra": float(r["s_ra"]), "dec": float(r["s_dec"]), "poly": list(zip(reg[0::2], reg[1::2]))[:4],
                     "key": key, "url": str(r["access_url"])})
    return rows
