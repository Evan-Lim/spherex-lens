"""The 15 v19 targets (user-approved 2026-11-29) on the LOCKED test fields, v18 (cut 0.5) vs a candidate (its
training-chosen cut).  Reads results/<tag>.json + results/<tag>_test.npy written by train22.py --final.
Must be run with the same atlas22/verdicts.json as the training run (row order of train22.load()).
usage: python final15.py <tag>"""
import json, os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
TAG = sys.argv[1]; sys.argv = sys.argv[:1]
import train22 as T2                                       # noqa: E402


def main():
    R, nreal, _ = T2.load()
    res = json.load(open(os.path.join(HERE, "results", f"{TAG}.json"))); F = res["final"]; cut = F["cut"]
    q = np.load(os.path.join(HERE, "results", f"{TAG}_test.npy"))
    assert len(q) == len(R), (len(q), len(R))
    src = np.array([r["src"] for r in R]); te = np.array([r["test"] and r["group"] in T2.EVAL for r in R]); y = np.array([r["y"] for r in R])
    lab = np.array([r["label"] for r in R]); reg = np.array([r["region"] for r in R]).astype(str)
    snr = np.array([r.get("snr") or np.nan for r in R], float)
    rmk = np.array([T2.redmask(r) for r in R]); p18 = np.array([np.nan if r["p18"] is None else r["p18"] for r in R], float)
    real = te & (src == "real"); cat = real & (y == 1) & (lab == "changed_real"); neg = real & (y == 0)
    S =lambda p, c, m: T2.stars(R, p, c, m)
    pc = lambda t: round(100 * t[0] / max(t[1], 1), 1)

    def best_snr_groups(m):
        d = {}
        for i in np.where(m)[0]:
            d.setdefault(R[i]["star"], []).append(i)
        return d

    out = {"tag": TAG, "cut": cut, "test_fields": len(T2.EVAL), "eval_set": os.environ.get("EVAL_SET", "all locked"), "rows": {}}

    def row(name, m, target, kind="found"):
        a, b = S(p18, 0.5, m), S(q, cut, m)
        if kind == "found":
            ok = pc(b) >= target
        else:
            ok = pc(b) <= target
        out["rows"][name] = dict(v18=f"{a[0]}/{a[1]} ({pc(a)}%)", cand=f"{b[0]}/{b[1]} ({pc(b)}%)", target=target, n=b[1], PASS=bool(ok))

    row("1 changes on normal stars >= 60%", cat & ~rmk, 60)
    d = best_snr_groups(cat & ~rmk)
    med = [v for v in d.values() if 10 <= np.nanmax(snr[v]) < 50]
    f18 = sum(any(p18[i] >= .5 for i in v) for v in med); fc = sum(any(q[i] >= cut for i in v) for v in med)
    out["rows"]["2 medium normal-star changes (S/N 10-50) >= 50%"] = dict(v18=f"{f18}/{len(med)}", cand=f"{fc}/{len(med)}",
                                                                         target=50, n=len(med), PASS=bool(len(med) and 100 * fc / len(med) >= 50))
    row("3 globular cluster fields (GC_*) >= 40%", cat & (reg == "new_gc"), 40)
    row("4 changes in star clusters, all GC fields >= 50%", cat & (np.char.find(reg, "gc") >= 0), 50)
    row("5 RR Lyrae fields >= 75%", cat & ((np.char.find(reg, "rrl") >= 0) | (np.char.find(reg, "rr3") >= 0)), 75)
    row("6 young-star fields >= 60%", cat & (np.char.find(reg, "yso") >= 0), 60)
    row("7 uncatalogued changes, all >= 35%", te & np.isin(lab, ["uncat", "uncat_confirmed"]), 35)
    row("8 uncatalogued, ATLAS-confirmed >= 50% (>= 50 stars)", te & (lab == "uncat_confirmed"), 50)
    out["rows"]["8 uncatalogued, ATLAS-confirmed >= 50% (>= 50 stars)"]["PASS"] &= out["rows"]["8 uncatalogued, ATLAS-confirmed >= 50% (>= 50 stars)"]["n"] >= 50
    row("9 blazar fields >= 70% (>= 10 stars)", cat & ((np.char.find(reg, "blazar") >= 0) | (np.char.find(reg, "blz2") >= 0)), 70)
    out["rows"]["9 blazar fields >= 70% (>= 10 stars)"]["PASS"] &= out["rows"]["9 blazar fields >= 70% (>= 10 stars)"]["n"] >= 10
    Sm = json.load(open(os.path.join(HERE, "atlas22", "summary.json")))["control"]
    fr = 100 * Sm["confirmed"] / max(Sm["pairs"], 1)
    out["rows"]["10 ATLAS false-confirm rate <= 5% (300 control stars)"] = dict(
        v18="-", cand=f"{Sm['confirmed']}/{Sm['pairs']} pairs ({fr:.1f}%), {Sm['stars']} stars", target=5, n=Sm["stars"],
        PASS=bool(fr <= 5 and Sm["stars"] >= 300))
    cal = [b for b in F["calibration_test"] if b[1] >= 20 and b[2] is not None]
    worst = max((abs(b[2] - (float(b[0].split("-")[0]) + 0.05)) for b in cal), default=1.0)
    out["rows"]["11 calibration: every score band within +-10%"] = dict(v18="-", cand=f"worst band off by {100 * worst:.0f} pts",
                                                                       bands=F["calibration_test"], target=10, PASS=bool(worst <= 0.10))
    tsf = os.path.join(HERE, "results", f"timesplit_{TAG}.json")         # timesplit22.py <tag> (training fields only)
    if os.path.exists(tsf):
        ts = json.load(open(tsf))
        out["rows"]["12 time split (later data <= 5 pts worse)"] = dict(
            v18=f"{ts['late_found_v18'][0]}/{ts['late_found_v18'][1]}",
            cand=f"later changes found {ts['late_found_early_trained'][0]}/{ts['late_found_early_trained'][1]} (trained on earlier data) "
                 f"vs {ts['late_found_all_times'][0]} (all times): {ts['drop_points']} pts", target=5, PASS=bool(ts["PASS"]))
    else:
        out["rows"]["12 time split (later data <= 5 pts worse)"] = dict(v18="-", cand="not measured", target=5, PASS=False)
    # 13 completeness vs S/N (all test catalogued changes, best row per star)
    d = best_snr_groups(cat)
    bins = [(0, 7), (7, 10), (10, 15), (15, 20), (20, 50), (50, 1e9)]
    comp = []
    for lo, hi in bins:
        Sg = [v for v in d.values() if lo <= np.nanmax(snr[v]) < hi]
        comp.append([f"{lo}-{hi:g}", len(Sg), sum(any(q[i] >= cut for i in v) for v in Sg), sum(any(p18[i] >= .5 for i in v) for v in Sg)])
    s50 = next((b[0] for b in comp if b[1] and b[2] / b[1] >= 0.5), None)
    out["rows"]["13 50% found by S/N 15"] = dict(v18="-", cand=f"first S/N band with >= 50% found: {s50}", bins=comp, target=15,
                                                 PASS=bool(s50 is not None and float(s50.split("-")[0]) < 15))
    sizes = {k: v["n"] for k, v in out["rows"].items() if "n" in v and k[0] in "123456789" and not k.startswith("10")}
    out["rows"]["14 every group >= 30 stars"] = dict(v18="-", cand=str(sizes), target=30, PASS=bool(min(sizes.values()) >= 30))
    row("15 catalogued changes found >= 90%", cat, 90)
    row("guard: steady stars flagged <= 3%", neg, 3, kind="max")
    fk = F["fakes_per_field"]
    out["rows"]["guard: fakes per field <= 0.3"] = dict(v18=fk["v18"], cand=fk["cand"], target=0.3, PASS=bool(fk["cand"] <= 0.3))
    out["auc_test"] = F.get("auc_test")
    out["n_pass"] = sum(v["PASS"] for v in out["rows"].values()); out["n_rows"] = len(out["rows"])
    out["V19"] = all(v["PASS"] for v in out["rows"].values())
    json.dump(out, open(os.path.join(HERE, "results", f"{TAG}_final15.json"), "w"), indent=1)
    for k, v in out["rows"].items():
        print(f"{'PASS' if v['PASS'] else 'FAIL'}  {k:58s} v18 {str(v['v18']):>18s}  cand {v['cand']}")
    print("AUC", out["auc_test"], "| passed", out["n_pass"], "of", out["n_rows"], "| V19 name allowed:", out["V19"])


if __name__ == "__main__":
    main()
