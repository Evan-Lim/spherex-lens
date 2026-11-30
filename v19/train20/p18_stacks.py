"""P18: does comparing red (D4-D6) and blue (D1-D3) stacks as well as the all-detector stack find more REAL
changes, and how many extra detections does it add?  Website-path exposure choice (a4_website_path), Track-4
labels by position.  Usage (repo venv): python p18_stacks.py [patches...]"""
import json, os, re, sys, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import a4_website_path as A
from spherexlens.eval import harness

RED, BLUE = {"SPHEREx-D4", "SPHEREx-D5", "SPHEREx-D6"}, {"SPHEREx-D1", "SPHEREx-D2", "SPHEREx-D3"}
patches = sys.argv[1:] or ["LMC_Bar_E", "LMC_North", "Bulge_East", "M22", "SMC_Wing", "Baades_Window"]
tot = {"real": 0, "real_all": 0, "real_any": 0, "dets_all": 0, "dets_extra": 0, "steady": 0, "steady_any_extra": 0}
for patch in patches:
    lab = np.load(os.path.join(A.T4, "realexam8", f"{patch}.npz"), allow_pickle=True)
    L = lab["label4"].astype(str); P = lab["pair"].astype(str)
    J, ex = A.load_meta(patch); ra0, dec0 = J["ra"], J["dec"]
    for e in ex:
        try: e["lc"] = A.lnlam(e, ra0, dec0)
        except Exception: e["lc"] = np.nan
    cat = json.load(open(os.path.join(A.ROOT, "v17", "track2", "catalogs", f"{patch}.json")))
    nvis = 1 + max(e["visit"] for e in ex)
    field = dict(target=patch, meta={"meta": {"ra": ra0, "dec": dec0}}, ra=ra0, dec=dec0, npix=int(A.config.NPIX),
                 pixscale=float(A.config.PIXSCALE_ARCSEC), wcs=A.make_target_wcs(ra0, dec0, npix=int(A.config.NPIX)),
                 catalogs=cat.get("repo") or {}, exposures=[],
                 epoch_mjd={v: float(np.mean([e["mjd"] for e in ex if e["visit"] == v])) for v in range(nvis)})
    pairs = sorted(k for k in set(P[np.isin(L, ["changed_real", "steady"])]) if re.fullmatch(r"\d+-\d+", k))
    for key in pairs:
        va, vb = (int(x) for x in key.split("-"))
        groups, _ = A.website_groups(ex, va, vb)
        found = {}
        for name, sel in (("all", None), ("red", RED), ("blue", BLUE)):
            g = groups if sel is None else {v: [x for x in groups[v] if x["band"] in sel] for v in groups}
            if len(g[va]) < 1 or len(g[vb]) < 1:
                found[name] = []; continue
            try:
                st, nm, exc, nb, extra = harness.coadd(field, g)
                psf = harness.psf_from_extras(extra, [va, vb], [x["path"] for x in g[va] + g[vb]], field["pixscale"])
                D, S = harness.subtract(st[va], st[vb], harness.scalar_noise(nm[va]), harness.scalar_noise(nm[vb]), psf)
                found[name] = [harness.detection_position(d) for d in harness.detect(S, harness.dt_years(field, va, vb), None, field["pixscale"])]
            except Exception:
                found[name] = []
        def radec(p):
            return field["wcs"].pixel_to_world_values(p[1], p[0])
        allpos = [radec(p) for p in found["all"] if p]
        extra = [radec(p) for n in ("red", "blue") for p in found[n] if p and
                 all(np.hypot((q[0] - radec(p)[0]) * np.cos(np.radians(dec0)), q[1] - radec(p)[1]) * 3600 > 6 for q in allpos)]
        tot["dets_all"] += len(allpos); tot["dets_extra"] += len(extra)
        m = P == key
        for lra, ldec, ll in zip(lab["ra"][m].astype(float), lab["dec"][m].astype(float), L[m]):
            if ll not in ("changed_real", "steady"):
                continue
            near = lambda pos: any(np.hypot((q[0] - lra) * np.cos(np.radians(ldec)), q[1] - ldec) * 3600 < 6 for q in pos)
            if ll == "changed_real":
                tot["real"] += 1; a = near(allpos); tot["real_all"] += a; tot["real_any"] += a or near(extra)
            else:
                tot["steady"] += 1; tot["steady_any_extra"] += (not near(allpos)) and near(extra)
    print(patch, tot, flush=True)
json.dump(tot, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", "p18_stacks.json"), "w"), indent=1)
