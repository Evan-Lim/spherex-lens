"""Accuracy-page numbers for v19 and v18 on the SAME locked test, counted per CHANGE (one star between two visits),
not per detection row (a change seen in the all / blue / red stacks gives up to 3 rows).

Unit = (field, star, visit pair).  Real = catalogued change (changed_real); not real = steady star.  A unit's score =
its highest row score; flagged = score >= the model's cut (v19 0.755 from training data, v18 0.5 = its website cut).
Precision, recall, F1, PR-AUC, steady-star flag rate, confusion; 95% intervals by bootstrap over fields (1000);
calibration on real stars (score bands).  Writes results/accuracy27.json.
usage: T22_OUT=snap27/out T22_VERDICTS=snap27/verdicts.json BALANCE=1 python accuracy27.py"""
import glob, json, os, sys
import numpy as np
from sklearn.metrics import average_precision_score, precision_recall_curve

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import train22 as T2                                       # noqa: E402


def pairs_in_load_order():
    AV = T2.atlas(); out = []
    for f in sorted(glob.glob(os.path.join(T2.OUT, "a21_*.json"))):
        d = json.load(open(f)); patch = d["patch"]
        for r in d["rows"]:
            if r["label"] not in ("changed_real", "steady", "steady_cat", "catalogued_quiet"):
                continue
            k = (r["star_uid"] or "").replace(":", "_"); v = AV.get((k, patch, r["pair"]))
            if (r["label"] == "changed_real" and v == "contradicted") or (r["label"] != "changed_real" and v == "confirmed"):
                continue
            out.append(r["pair"])
    return out


def block(yu, su, gu, cut, n_boot=1000, seed=19):
    pred = su >= cut
    tp, fp = int((pred & (yu == 1)).sum()), int((pred & (yu == 0)).sum())
    fn, tn = int((~pred & (yu == 1)).sum()), int((~pred & (yu == 0)).sum())
    P = tp / max(tp + fp, 1); Rc = tp / max(tp + fn, 1); F = 2 * P * Rc / max(P + Rc, 1e-9)
    ap = float(average_precision_score(yu, su)); fpr = fp / max(fp + tn, 1)
    rng = np.random.default_rng(seed); fields = np.unique(gu); idx_by = {f: np.where(gu == f)[0] for f in fields}
    bs = {k: [] for k in ("precision", "recall", "f1", "pr_auc", "steady_flag_rate")}
    for _ in range(n_boot):
        idx = np.concatenate([idx_by[f] for f in rng.choice(fields, len(fields))])
        yy, ss = yu[idx], su[idx]
        if yy.sum() == 0 or (yy == 0).sum() == 0:
            continue
        pp = ss >= cut; t = (pp & (yy == 1)).sum(); p_ = t / max(pp.sum(), 1); r_ = t / yy.sum()
        bs["precision"].append(p_); bs["recall"].append(r_); bs["f1"].append(2 * p_ * r_ / max(p_ + r_, 1e-9))
        bs["pr_auc"].append(average_precision_score(yy, ss)); bs["steady_flag_rate"].append((pp & (yy == 0)).sum() / (yy == 0).sum())
    ci = {k: [round(float(np.percentile(v, 2.5)), 4), round(float(np.percentile(v, 97.5)), 4)] for k, v in bs.items()}
    pc, rc, _ = precision_recall_curve(yu, su); step = max(1, len(pc) // 40)
    cal = []
    for lo in np.arange(0, 1, 0.1):
        k = (su >= lo) & ((su < lo + 0.1) if lo < 0.9 else (su <= 1))
        cal.append([round(float(lo + 0.05), 2), round(float(yu[k].mean()), 3) if k.any() else None, int(k.sum())])
    return dict(precision=round(P, 4), recall=round(Rc, 4), f1=round(F, 4), pr_auc=round(ap, 4),
                steady_flag_rate=round(fpr, 4), ci95=ci, confusion=dict(tp=tp, fp=fp, fn=fn, tn=tn),
                n=int(len(yu)), n_real=int(yu.sum()), n_steady=int((yu == 0).sum()), n_fields=int(len(fields)), cut=cut,
                pr_curve=[[round(float(r_), 4), round(float(p_), 4)] for r_, p_ in list(zip(rc, pc))[::step]],
                calibration=cal)


def main():
    R, _, _ = T2.load(); q = np.load(os.path.join(HERE, "results", "cand27_test.npy"))
    cut = json.load(open(os.path.join(HERE, "results", "cand27.json")))["final"]["cut"]
    pairs = pairs_in_load_order()
    src = np.array([r["src"] for r in R]); te = np.array([r["test"] for r in R]); y = np.array([r["y"] for r in R])
    lab = np.array([r["label"] for r in R]); p18 = np.array([np.nan if r["p18"] is None else r["p18"] for r in R], float)
    m = np.where(te & (src == "real") & ((lab == "changed_real") | (y == 0)))[0]
    U = {}
    for i in m:
        k = (R[i]["group"], R[i]["star"], pairs[i])
        u = U.setdefault(k, dict(y=int(y[i]), g=R[i]["group"], v19=-1.0, v18=-1.0))
        u["v19"] = max(u["v19"], float(np.nan_to_num(q[i], nan=-1))); u["v18"] = max(u["v18"], float(np.nan_to_num(p18[i], nan=-1)))
    yu = np.array([u["y"] for u in U.values()]); gu = np.array([u["g"] for u in U.values()])
    out = {"unit": "one star between two visits (field, star, visit pair); score = its best detection",
           "rows": int(len(m)), "v19": block(yu, np.array([u["v19"] for u in U.values()]), gu, cut),
           "v18": block(yu, np.array([u["v18"] for u in U.values()]), gu, 0.5)}
    json.dump(out, open(os.path.join(HERE, "results", "accuracy27.json"), "w"), indent=1)
    for k in ("v18", "v19"):
        b = out[k]
        print(k, {x: b[x] for x in ("precision", "recall", "f1", "pr_auc", "steady_flag_rate", "confusion", "n_real", "n_steady", "n_fields", "cut")})
        print("   ci", b["ci95"]); print("   calibration", b["calibration"])


if __name__ == "__main__":
    main()
