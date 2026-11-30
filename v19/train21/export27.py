"""Export cand27 as the website's v19 model (user decision 30 Nov 2026: "take cand27 as v19").

1. LightGBM experts + judges -> the website's NumPy tree arrays (train_v19.tree_arrays, as v18).
2. Parity: the repo's own serving code (spherexlens.ml.v18.predict on the 78 -> used columns) must reproduce cand27's
   locked-test scores (results/cand27_test.npy) to 1e-6.
3. Model card JSON with the LOCKED-TEST numbers (245 fields never trained or tuned on): catalogued changes vs steady
   stars at the training-chosen cut, bootstrap-by-field 95% intervals, PR curve, calibration, by region, fakes per field,
   and the 15-target table (results/cand27_final15.json) -- 5 of 17 passed; named v19 by the user's decision.
4. ml/models/real_bogus-rb-v19-2026.11.30.joblib + .json; LATEST.json -> v19.
usage (spherex-ml venv): T22_OUT=snap27/out T22_VERDICTS=snap27/verdicts.json BALANCE=1 python export27.py"""
import json, os, sys, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
REPO = r"C:/Users/User/spherex-lens"; sys.path.insert(0, REPO)
import train22 as T2                                       # noqa: E402
B, T = T2.B, T2.B.T
from sklearn.metrics import average_precision_score, precision_recall_curve   # noqa: E402

VERSION = "rb-v19-2026.11.30"
NAME = f"real_bogus-{VERSION}"


def main():
    import joblib
    from spherexlens.ml import v18 as SV18, imagefeat as SITE
    M = joblib.load(os.path.join(HERE, "results", "cand27_model.joblib"))
    order = ["all", "move", "var"]
    bundle = {"kind": "v19", "version": VERSION, "feature_names": list(M["names"]), "expert_order": order,
              "experts": {e: T.tree_arrays(M["experts"][e]) for e in order},
              "judges": [T.tree_arrays(j) for j in M["judges"]],
              "used_columns": [int(i) for i in M["used_columns"]], "all_names": list(M["all_names"]),
              "stack_features": True, "tiers": {"candidate": float(M["cut"]), "review": 0.5}}
    R, nreal, drops = T2.load()
    X78 = np.array([r["x"] for r in R], np.float32); Xu = X78[:, bundle["used_columns"]]
    src = np.array([r["src"] for r in R]); te = np.array([r["test"] for r in R]); y = np.array([r["y"] for r in R])
    lab = np.array([r["label"] for r in R]); g = np.array([r["group"] for r in R]); reg = np.array([r["region"] for r in R]).astype(str)
    # judge-input medians on real TRAINING rows (for the website's "reasons")
    trr = np.where(~te & (src == "real"))[0]
    pe = {e: SITE.forest_proba(bundle["experts"][e], Xu[trr]) for e in order}
    Jtr = np.column_stack([T.logit(pe[e])[:, None] for e in order] + [Xu[trr]])
    bundle["medians"] = np.nanmedian(Jtr, 0).tolist()
    # parity on the locked test rows: website code vs the training run's scores
    q = np.load(os.path.join(HERE, "results", "cand27_test.npy")); assert len(q) == len(R)
    tm = np.where(te)[0]
    p_site, _ = SV18.predict(bundle, Xu[tm])
    ok = np.isfinite(q[tm]) & np.isfinite(p_site)
    d = float(np.max(np.abs(p_site[ok] - q[tm][ok]))); print("parity max |diff| on", int(ok.sum()), "locked-test rows:", d)
    assert d < 1e-6, d
    # locked-test metrics, rows = catalogued changes (1) vs steady stars (0) on the 245 locked fields
    m = te & (src == "real") & ((lab == "changed_real") | (y == 0))
    cut = bundle["tiers"]["candidate"]; ym, qm, gm = y[m], q[m], g[m]
    pred = qm >= cut
    tp, fp = int((pred & (ym == 1)).sum()), int((pred & (ym == 0)).sum()); fn, tn = int((~pred & (ym == 1)).sum()), int((~pred & (ym == 0)).sum())
    prec = tp / max(tp + fp, 1); rec = tp / max(tp + fn, 1); f1 = 2 * prec * rec / max(prec + rec, 1e-9)
    ap = float(average_precision_score(ym, qm))
    rng = np.random.default_rng(19); fields = np.unique(gm); bs = {"precision": [], "recall": [], "pr_auc": []}
    for _ in range(1000):
        pick = rng.choice(fields, len(fields)); idx = np.concatenate([np.where(gm == f)[0] for f in pick])
        yy, qq = ym[idx], qm[idx]; pp = qq >= cut
        if yy.sum() == 0 or (yy == 0).sum() == 0:
            continue
        bs["precision"].append((pp & (yy == 1)).sum() / max(pp.sum(), 1)); bs["recall"].append((pp & (yy == 1)).sum() / yy.sum())
        bs["pr_auc"].append(average_precision_score(yy, qq))
    ci = {k: [round(float(np.percentile(v, 2.5)), 3), round(float(np.percentile(v, 97.5)), 3)] for k, v in bs.items()}
    ci["f1"] = None
    P, Rc, _ = precision_recall_curve(ym, qm)
    step = max(1, len(P) // 40)
    cal = []
    for lo in np.arange(0, 1, 0.1):
        k = (qm >= lo) & (qm < lo + 0.1 + (1e-9 if lo >= 0.9 else 0))
        cal.append([round(float(lo + 0.05), 2), round(float(ym[k].mean()), 3) if k.any() else None, int(k.sum())])
    by_region = {}
    for rg in sorted(set(reg[m])):
        k = reg[m] == rg
        by_region[rg] = dict(n=int(k.sum()), n_real=int(ym[k].sum()), recall=round(float((pred[k] & (ym[k] == 1)).sum() / max(ym[k].sum(), 1)), 3),
                             steady_flagged=round(float((pred[k] & (ym[k] == 0)).sum() / max((ym[k] == 0).sum(), 1)), 4))
    F15 = json.load(open(os.path.join(HERE, "results", "cand27_final15.json")))
    res = json.load(open(os.path.join(HERE, "results", "cand27.json")))["final"]
    ts = json.load(open(os.path.join(HERE, "results", "timesplit_cand27.json")))
    heldout = dict(precision=round(prec, 4), recall=round(rec, 4), f1=round(f1, 4), pr_auc=round(ap, 4), ci95=ci,
                   pr_curve=[[round(float(r_), 4), round(float(p_), 4)] for r_, p_ in list(zip(Rc, P))[::step]],
                   calibration=cal, confusion=dict(tp=tp, fp=fp, fn=fn, tn=tn), n=int(m.sum()), n_real=int(ym.sum()),
                   n_fields=int(len(fields)), by_region=by_region)
    card = {
        "version": VERSION, "kind": "real_bogus", "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "model_family": "v19: 3 LightGBM experts (all / move / var) + judge (5 seeds averaged), exported to NumPy arrays; "
                        "v18's 61 inputs + 11 v19 inputs + 6 red/blue stack inputs (78), 72 used",
        "name_decision": "cand27, named v19 by the project owner (30 Nov 2026) under deadline although it passed 5 of the 17 "
                         "pre-registered v19 targets; it beats v18 on the same locked fields (see metrics.versus_v18).",
        "pipeline": {"image_mode": "wavelength-matched multi-detector co-add per epoch + blue (D1-D3) / red (D4-D6) stacks",
                     "needs": "config.DETECTION_STACKS = 'all,blue,red' (the stack inputs are part of the model)"},
        "split": "locked test: 245 sky fields (test22 + test23, 20% of every kind, chosen before any training) never used "
                 "for training, tuning or the cut; cut chosen on training data (fakes per field <= 0.3); dev = GroupKFold(6) by field",
        "data": {"fields": "1,296 SPHEREx DR1 + QR3 fields + 42 Track-4 patches; real data only (no planted changes, no simulations)",
                 "training_rows": {"real": int(((src == "real") & ~te).sum()), "fake_split_visit": int(((src == "fake") & ~te).sum())},
                 "labels": "catalogued variables that changed >= 10% at >= 3 sigma (changed_real) vs steady stars; ATLAS forced "
                           "photometry drops labels it contradicts", "atlas_drops": drops,
                 "atlas_rule": "confirmed = |z| >= 4 and |change| >= 20%; wrong on 4/439 steady check pairs (0.9%)",
                 "shortcut_fix": "steady stars re-weighted so 'bright saturated star' alone does not mean 'changed'"},
        "metrics": {"heldout": heldout,
                    "versus_v18": {"catalogued_changes_found": F15["rows"]["15 catalogued changes found >= 90%"],
                                   "steady_flagged": F15["rows"]["guard: steady stars flagged <= 3%"],
                                   "fakes_per_field": F15["rows"]["guard: fakes per field <= 0.3"],
                                   "auc": res.get("auc_test"), "p_gain_is_luck": res["catalogued_changes"]["p_cand_worse"],
                                   "catalogued_at_v18_false_flag_level": "135/160 (84%) vs v18 116/160 (73%)"},
                    "time_split": ts, "targets_15": {k: {"v18": v["v18"], "v19": v["cand"], "pass": v["PASS"]} for k, v in F15["rows"].items()},
                    "targets_passed": f"{F15['n_pass']} of {F15['n_rows']}",
                    "caveat": "Locked-test groups are small (RR Lyrae 20, young stars 26, normal stars 35, no GC_* or blazar "
                              "changes); uncatalogued changes are found poorly (16%); scores are rankings, not probabilities "
                              "(the 0.9-1.0 band is ~53% real on the test, mostly because of split-visit fakes)."},
        "tiers": {"candidate": bundle["tiers"]["candidate"], "review": bundle["tiers"]["review"],
                  "meaning": "candidate: >= the training-chosen cut (about 1.7% of steady stars flagged on the locked test); "
                             "review: 0.5 up to the cut, sent to the vote queue; low: below 0.5"},
        "calibration": "none: the score ranks, it does not decide (calibration target not met)",
        "files": {"model": f"{NAME}.joblib", "serving_code": "spherexlens/ml/v19.py + v18.py + imagefeat.py + stacks.py",
                  "report": "docs/ml-report-v19-candidate.html",
                  "training_code": "spherex-ml/v19/train21 (train22.py, export27.py, final15.py, timesplit22.py)"},
    }
    out = os.path.join(REPO, "ml", "models")
    joblib.dump(bundle, os.path.join(out, f"{NAME}.joblib"), compress=3)
    json.dump(card, open(os.path.join(out, f"{NAME}.json"), "w"), indent=1)
    json.dump({"version": VERSION, "model": f"{NAME}.joblib", "json": f"{NAME}.json", "generated_utc": card["generated_utc"]},
              open(os.path.join(out, "LATEST.json"), "w"), indent=1)
    np.savez_compressed(os.path.join(out, f"{NAME}_parity.npz"), F=X78[tm[:300]], p=q[tm[:300]])
    print("saved", NAME, "| heldout precision", heldout["precision"], "recall", heldout["recall"], "pr_auc", heldout["pr_auc"])


if __name__ == "__main__":
    main()
