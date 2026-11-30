"""v19 training for the 10x data round (audit22 S1-S6), built on train21's recipe and helpers.

Data (website path, red/blue stacks on):
  real     out/a21_*.json   changed_real -> 1, steady / catalogued_quiet -> 0, steady_cat -> 0 at half weight
           S4: a label ATLAS contradicts is dropped (changed_real "contradicted", steady "confirmed")
  uncat    out/extra_uncat.json  uncatalogued changes (S1): ATLAS-confirmed -> 1 (real); the rest only scored (test)
  planted  out/p22_*.json   S2 planted changes on ordinary stars -> 1, share SHARE_PLANT of the real weight
  fake     out/c21_null_*.json (18 website fields) + out/c22_null_*.json (S5 training fields) -> 0, share SHARE_FAKE
  sim      v18's simulations, share SHARE_SIM (default 0.25)
Inputs: train21's 78 minus DROP, plus col0 / col1 dropped (P22: second copy of star colour).
LOCKED TEST (test22.json, S6/P29): its fields never enter training, tuning or the cut choice.

Modes:
  dev    (default) GroupKFold(6) out-of-fold on the training fields; per-region / per-source report
  final  fit on all training rows; the cut is chosen on training data only (out-of-fold, fakes per field <= FAKE_TARGET on
         the training fake fields); scores calibrated (isotonic on the out-of-fold scores); then ONE evaluation on the locked
         test fields: the v19 gates against v18 with bootstrap.  --save writes the serving bundle.
usage (spherex-ml venv): python train22.py [--tag T] [--final] [--save] [--no-sim]"""
import argparse, glob, json, os, sys
import numpy as np
from sklearn.model_selection import GroupKFold
from sklearn.metrics import roc_auc_score

HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.environ.get("T22_OUT", os.path.join(HERE, "out"))   # T22_OUT: frozen snapshot
os.environ.setdefault("T21_EXTRA_DROP", "col0,col1")
import train21 as B                                       # noqa: E402  vec, region, star_table, NAMES, USED (with col0/col1 dropped)
T = B.T
# User decision (29 Nov 2026): v19 uses NO made-up data -- no planted changes, no simulations (both default 0).
# 'fake' rows are NOT made up: they are false alarms found in REAL SPHEREx images (one visit split in two halves).
SHARE = {"real": 1.0, "planted": float(os.environ.get("SHARE_PLANT", 0)), "fake": float(os.environ.get("SHARE_FAKE", 0.25)),
         "sim": float(os.environ.get("SHARE_SIM", 0))}
# Shortcut fix (adv22, columns re-checked 29 Nov): real changes are mostly bright SATURATED stars -- masked_frac > 0.5 for
# 72% of changed rows vs 22% of steady (AUC 0.78), snr AUC 0.76.  (No colour input is left after dropping col0/col1;
# col4 is col_slope, not a colour.)  Steady stars are reweighted so that, cell by cell (masked? x star flux x S/N),
# they look like the changed stars -- "bright / masked" alone no longer means "changed".
BALANCE = os.environ.get("BALANCE", "1") == "1"
IM, IC, IS = B.NAMES.index("masked_frac"), B.NAMES.index("der4"), B.NAMES.index("snr")   # der4 = log_flux_a


def redmask(r):
    """steady-star look-alikes of the real changes: mostly masked (saturated bright star), masked_frac > 0.5."""
    return bool(np.nan_to_num(r["x"][IM]) > 0.5)
FAKE_TARGET = float(os.environ.get("FAKE_TARGET", 0.3))
TEST = set(json.load(open(os.path.join(HERE, "test22.json")))["test"])
TEST22 = set(TEST)
if os.path.exists(os.path.join(HERE, "test23.json")):    # S8 locked test fields
    TEST |= set(json.load(open(os.path.join(HERE, "test23.json")))["test"])
# Fields SCORED in --final (all locked fields stay out of training either way).  EVAL_SET=test22 keeps the S8 locked
# fields (test23) unseen, so a later v19 decision on them is still a first look (cand26, 30 Nov).
EVAL = TEST22 if os.environ.get("EVAL_SET") == "test22" else TEST
WEB = B.WEB


def atlas():
    p = os.environ.get("T22_VERDICTS", os.path.join(HERE, "atlas22", "verdicts.json"))
    V = json.load(open(p)) if os.path.exists(p) else {}
    return {(k, q["patch"], q["pair"]): q["verdict"] for k, v in V.items() for q in v["pairs"]}


def load():
    AV = atlas(); R = []; nreal = {}; drops = {"changed_contradicted": 0, "steady_confirmed": 0}
    for f in sorted(glob.glob(os.path.join(OUT, "a21_*.json"))):
        d = json.load(open(f)); patch = d["patch"]
        for r in d["rows"]:
            if r["label"] not in ("changed_real", "steady", "steady_cat", "catalogued_quiet"):
                continue
            key = (r["star_uid"] or "").replace(":", "_")
            v = AV.get((key, patch, r["pair"]))
            if r["label"] == "changed_real" and v == "contradicted":
                drops["changed_contradicted"] += 1; continue
            if r["label"] != "changed_real" and v == "confirmed":
                drops["steady_confirmed"] += 1; continue
            R.append(dict(src="real", y=int(r["label"] == "changed_real"), group=patch, region=B.region(patch), label=r["label"],
                          star=r["star_uid"] or f"{patch}:{r['ra']:.5f}", kind=r["kind"] or "", stack=r.get("stack", "all"),
                          p18=r["p"], x=B.vec(r), atlas=v, test=patch in TEST, cat=None, area=None, snr=r.get("snr")))
    E = json.load(open(os.path.join(OUT, "extra_uncat.json"))) if os.path.exists(os.path.join(OUT, "extra_uncat.json")) else []
    for r in E:
        v = AV.get((r["star_uid"].replace(":", "_"), r["patch"], r["pair"]))
        R.append(dict(src="real" if v == "confirmed" else "uncat_test", y=1, group=r["patch"], region=B.region(r["patch"]),
                      label="uncat_confirmed" if v == "confirmed" else "uncat", star=r["star_uid"], kind=r["kind"] or "",
                      stack=r.get("stack", "all"), p18=r["p"], x=B.vec(r), atlas=v, test=r["patch"] in TEST, cat=None, area=None,
                      snr=r.get("snr")))
    for f in sorted(glob.glob(os.path.join(OUT, os.environ.get("PLANT_GLOB", "p23_*.json")))) if SHARE["planted"] > 0 else []:
        d = json.load(open(f))
        for r in d["rows"]:
            R.append(dict(src="planted", y=1, group=d["patch"], region=B.region(d["patch"]), label="planted", star=r["star_uid"],
                          kind=r["kind"] or "", stack=r.get("stack", "all"), p18=r["p"], x=B.vec(r), atlas=None,
                          test=d["patch"] in TEST, cat=None, area=None, snr=r.get("snr"), plant_f=r.get("plant_f")))
    for pat in ("c21_null_*.json", "c22_null_*.json"):
        for f in sorted(glob.glob(os.path.join(OUT, pat))):
            d = json.load(open(f))
            nreal[d["field"]] = len([x for x in d["realisations"] if "error" not in x])
            for r in d["rows"]:
                R.append(dict(src="fake", y=0, group=d["field"], region="fake", label="fake", star="", kind=r["kind"] or "",
                              stack=r.get("stack", "all"), p18=r["p"], x=B.vec(r), atlas=None, test=d["field"] in TEST,
                              cat=r["cat"], area=r["area_scale"], snr=r.get("snr")))
    return R, nreal, drops


def weights(R):
    n = len(R); w = np.zeros(n); src = np.array([r["src"] for r in R]); y = np.array([r["y"] for r in R])
    g = np.array([r["group"] for r in R])
    for s in ("real", "planted"):
        by = {}
        for i in np.where(src == s)[0]:
            by.setdefault((R[i]["star"], R[i]["y"]), []).append(i)
        for idx in by.values():
            tot = 0.5 if all(R[i]["label"] == "steady_cat" for i in idx) else 1.0
            w[idx] = tot / len(idx)
    for s in ("fake", "sim"):
        m = np.where(src == s)[0]
        for gg in np.unique(g[m]):
            k = m[g[m] == gg]
            ww = np.array([R[i].get("w0", 1.0) for i in k]); w[k] = ww / max(ww.sum(), 1e-12)
    if BALANCE:                                          # steady real rows: cell-by-cell match to the changed real rows
        rm = src == "real"
        X = np.array([R[i]["x"] for i in np.where(rm)[0]], float)
        mk = (np.nan_to_num(X[:, IM]) > 0.5).astype(int)
        def terc(v):
            e = np.nanquantile(v, [1 / 3, 2 / 3]); return np.searchsorted(e, np.nan_to_num(v, nan=e[0]))
        cell = np.full(n, -1); cell[rm] = mk * 9 + terc(X[:, IC]) * 3 + terc(X[:, IS])
        pos, neg = rm & (y == 1), rm & (y == 0)
        tn = w[neg].sum()
        for c in np.unique(cell[rm]):
            fp = w[pos & (cell == c)].sum() / max(w[pos].sum(), 1e-12)
            fn = w[neg & (cell == c)].sum() / max(w[neg].sum(), 1e-12)
            if fn > 0:
                w[neg & (cell == c)] *= float(np.clip(fp / fn, 0.2, 10.0))
        w[neg] *= tn / max(w[neg].sum(), 1e-12)
    ORD_W = float(os.environ.get("ORD_W", 1.0))           # extra weight for real changes on ordinary (unsaturated) stars
    if ORD_W != 1.0:
        tp = w[(src == "real") & (y == 1)].sum()
        om = np.array([R[i]["src"] == "real" and R[i]["y"] == 1 and not redmask(R[i]) for i in range(n)])
        w[om] *= ORD_W
        w[(src == "real") & (y == 1)] *= tp / max(w[(src == "real") & (y == 1)].sum(), 1e-12)
    real_tot = w[src == "real"].sum()
    for s, sh in SHARE.items():
        m = src == s
        if s != "real" and m.any():
            w[m] *= sh * real_tot / w[m].sum()
    w[y == 0] *= w[y == 1].sum() / max(w[y == 0].sum(), 1e-12)
    return (w / w[w > 0].mean()).astype(np.float32)


def fpf(R, q, cut, nreal, fields):
    src = np.array([r["src"] for r in R]); cat = np.array([r["cat"] for r in R]); area = np.array([r["area"] or 0 for r in R], float)
    g = np.array([r["group"] for r in R])
    m = (src == "fake") & np.isin(cat, list(WEB)) & (np.nan_to_num(q, nan=-1) >= cut) & np.isin(g, list(fields))
    return float(area[m].sum() / max(sum(nreal[f] for f in fields), 1))


def stars(R, q, cut, mask):
    d = {}
    for i in np.where(mask)[0]:
        d[R[i]["star"]] = d.get(R[i]["star"], False) or bool(np.nan_to_num(q[i], nan=-1) >= cut)
    return sum(d.values()), len(d)


def per_star_diff(R, qa, ca, qb, cb, mask):
    d = {}
    for i in np.where(mask)[0]:
        a, b = d.get(R[i]["star"], (False, False))
        d[R[i]["star"]] = (a or bool(np.nan_to_num(qa[i], nan=-1) >= ca), b or bool(np.nan_to_num(qb[i], nan=-1) >= cb))
    return np.array([int(b) - int(a) for a, b in d.values()], float)


def boot(x, B_=4000, seed=0):
    if not len(x):
        return [0, 0], 1.0
    rng = np.random.default_rng(seed)
    s = np.array([x[rng.integers(0, len(x), len(x))].sum() for _ in range(B_)])
    return [float(np.percentile(s, 2.5)), float(np.percentile(s, 97.5))], s


def gates(R, q, cut, nreal, test_fake_fields, tag):
    """The v19 gates on rows of mask 'test' (locked test fields), v18 at 0.5 vs candidate at its training-chosen cut."""
    src = np.array([r["src"] for r in R]); y = np.array([r["y"] for r in R])
    te = np.array([r["test"] and r["group"] in EVAL for r in R])
    reg = np.array([r["region"] for r in R]).astype(str); lab = np.array([r["label"] for r in R])
    p18 = np.array([np.nan if r["p18"] is None else r["p18"] for r in R], float)
    realT = te & (src == "real")
    cat_pos = realT & (y == 1) & (lab == "changed_real")
    unc_pos = te & np.isin(lab, ["uncat_confirmed", "uncat"]) & (y == 1)
    unc_conf = te & (lab == "uncat_confirmed")
    neg = realT & (y == 0); gcneg = neg & np.char.endswith(reg, "gc2")
    rmk = np.array([redmask(r) for r in R])
    out = {"tag": tag, "cut": cut, "test_fields": len(EVAL), "eval_set": os.environ.get("EVAL_SET", "all locked")}
    for name, m in (("catalogued_changes", cat_pos), ("uncatalogued_changes_all", unc_pos), ("uncatalogued_confirmed", unc_conf),
                    ("changes_on_ordinary_stars", cat_pos & ~rmk), ("steady_flagged", neg), ("steady_flagged_clusters", gcneg),
                    ("steady_flagged_red_or_masked", neg & rmk)):
        a, b = stars(R, p18, 0.5, m), stars(R, q, cut, m)
        dx = per_star_diff(R, p18, 0.5, q, cut, m)
        ci, s = boot(dx)
        worse = float(np.mean(s < 0)) if "steady" not in name else float(np.mean(s > 0))
        out[name] = dict(v18=a, cand=b, diff=float(dx.sum()), ci95=ci, p_cand_worse=round(worse, 4) if not isinstance(s, float) else None)
    out["fakes_per_field"] = dict(v18=round(fpf(R, p18, 0.5, nreal, test_fake_fields), 3), cand=round(fpf(R, q, cut, nreal, test_fake_fields), 3),
                                  fields=len(test_fake_fields))
    m = realT | unc_pos
    try:
        out["auc_test"] = dict(v18=round(float(roc_auc_score(y[m], np.nan_to_num(p18[m]))), 3), cand=round(float(roc_auc_score(y[m], q[m])), 3))
    except ValueError:
        pass
    pct = lambda t: round(100 * t[0] / max(t[1], 1), 1)
    out["GATES"] = {
        "catalogued >= 75%": [pct(out["catalogued_changes"]["cand"]), pct(out["catalogued_changes"]["cand"]) >= 75],
        "uncatalogued (confirmed) >= 50%": [pct(out["uncatalogued_confirmed"]["cand"]), pct(out["uncatalogued_confirmed"]["cand"]) >= 50],
        "fakes/field <= 0.3": [out["fakes_per_field"]["cand"], out["fakes_per_field"]["cand"] <= 0.3],
        "steady flags <= v18": [out["steady_flagged"]["cand"][0], out["steady_flagged"]["cand"][0] <= out["steady_flagged"]["v18"][0]],
        "cluster steady flags <= v18": [out["steady_flagged_clusters"]["cand"][0],
                                        out["steady_flagged_clusters"]["cand"][0] <= out["steady_flagged_clusters"]["v18"][0]],
        "red/masked steady flags <= v18 (shortcut)": [out["steady_flagged_red_or_masked"]["cand"][0],
                                                      out["steady_flagged_red_or_masked"]["cand"][0] <= out["steady_flagged_red_or_masked"]["v18"][0]],
        "ordinary-star changes >= v18 (shortcut)": [out["changes_on_ordinary_stars"]["cand"][0],
                                                    out["changes_on_ordinary_stars"]["cand"][0] >= out["changes_on_ordinary_stars"]["v18"][0]],
        "gains not luck (p<0.05)": [out["catalogued_changes"]["p_cand_worse"], (out["catalogued_changes"]["p_cand_worse"] or 1) < 0.05],
    }
    out["ALL_GATES_PASS"] = all(v[1] for v in out["GATES"].values())
    return out


def predict_full(experts, judges, Xt):
    """Full-model score: the three experts' logits + inputs -> mean of the judges (as fit_full / the website's v18.predict)."""
    L = np.column_stack([T.logit(experts[e].predict_proba(Xt)[:, 1]) for e in ("all", "move", "var")])
    J = np.column_stack([L, Xt])
    return np.mean([j.predict_proba(J)[:, 1] for j in judges], 0)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--tag", default="cand23"); ap.add_argument("--final", action="store_true")
    ap.add_argument("--save", action="store_true"); ap.add_argument("--no-sim", action="store_true"); a = ap.parse_args()
    R, nreal, drops = load()
    if not a.no_sim and SHARE["sim"] > 0:
        S, Xs = B.load_sim()
        for s in S:
            s.update(test=False, atlas=None, snr=None)
        R = R + S
    else:
        Xs = None
    X = np.array([r["x"] for r in R if r["src"] != "sim"], np.float32)
    if Xs is not None:
        X = np.vstack([X, Xs]).astype(np.float32)
    X = X[:, B.USED]
    src = np.array([r["src"] for r in R]); te = np.array([r["test"] for r in R]); y = np.array([r["y"] for r in R])
    g = np.array([r["group"] for r in R]); k = np.array([r["kind"] for r in R])
    train = ~te & (src != "uncat_test")
    w = np.zeros(len(R), np.float32)
    w[train] = weights([R[i] for i in np.where(train)[0]])
    print({s: int((train & (src == s)).sum()) for s in SHARE}, "| test rows", int(te.sum()), "| ATLAS drops", drops,
          "| groups", len(np.unique(g[train])), flush=True)
    train_fake_fields = [f for f in nreal if f not in TEST]; test_fake_fields = [f for f in nreal if f in EVAL]
    # out-of-fold on the training fields (+ never-trained uncat rows of those fields)
    p = np.full(len(R), np.nan)
    idx_tr = np.where(train)[0]; extra = np.where(~te & (src == "uncat_test"))[0]
    for i, (a_, b_) in enumerate(GroupKFold(6).split(idx_tr, y[idx_tr], g[idx_tr])):
        tr, ho = idx_tr[a_], idx_tr[b_]
        ex = extra[np.isin(g[extra], np.unique(g[ho]))]
        sel = np.concatenate([ho, ex])
        p[sel] = T.fit_predict(X[tr], y[tr], w[tr], k[tr], g[tr], X[sel], k[sel])
        print("fold", i, "done", flush=True)
    # cut chosen on TRAINING data only: lowest cut with training fakes per field <= FAKE_TARGET
    cut = next((float(c) for c in np.round(np.arange(0.05, 0.995, 0.005), 3)
                if fpf(R, p, c, nreal, train_fake_fields) <= FAKE_TARGET), 0.99)
    res = {"tag": a.tag, "share": SHARE, "drops": drops, "cut_from_training": cut, "fake_target": FAKE_TARGET,
           "dropped_features": sorted(B.DROP)}
    nonsim = src != "sim"
    devmask = ~te & nonsim
    p18 = np.array([np.nan if r["p18"] is None else r["p18"] for r in R], float)
    reg = np.array([r["region"] for r in R]).astype(str); lab = np.array([r["label"] for r in R])
    dev = {}
    for rg in sorted(set(reg[devmask & (src == "real")])) + ["ALL"]:
        m = devmask & (src == "real") & ((reg == rg) if rg != "ALL" else True)
        dev[rg] = {n: dict(changed=stars(R, q, c, m & (y == 1) & (lab == "changed_real")), steady_flagged=stars(R, q, c, m & (y == 0)))
                   for n, q, c in (("v18", p18, 0.5), ("cand", p, cut))}
    dev["uncat_all"] = {n: stars(R, q, c, devmask & np.isin(lab, ["uncat", "uncat_confirmed"])) for n, q, c in (("v18", p18, .5), ("cand", p, cut))}
    rmk = np.array([redmask(r) for r in R])
    real = devmask & (src == "real")
    dev["shortcut"] = {n: dict(steady_flagged_red_or_masked=stars(R, q, c, real & (y == 0) & rmk),
                               steady_flagged_ordinary=stars(R, q, c, real & (y == 0) & ~rmk),
                               changed_found_red_or_masked=stars(R, q, c, real & (y == 1) & (lab == "changed_real") & rmk),
                               changed_found_ordinary=stars(R, q, c, real & (y == 1) & (lab == "changed_real") & ~rmk))
                       for n, q, c in (("v18", p18, .5), ("cand", p, cut))}
    dev["fakes_per_field_train"] = dict(v18=round(fpf(R, p18, .5, nreal, train_fake_fields), 3), cand=round(fpf(R, p, cut, nreal, train_fake_fields), 3))
    res["dev"] = dev
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    np.save(os.path.join(HERE, "results", f"{a.tag}_oof.npy"), p)
    if a.final:
        from sklearn.isotonic import IsotonicRegression
        m = train & nonsim & np.isfinite(p)
        iso = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(p[m], y[m], sample_weight=w[m])
        experts, judges, _ = T.fit_full(X[train], y[train], w[train], k[train], g[train])
        qt = np.full(len(R), np.nan); tm = np.where(te & np.array([r["group"] in EVAL for r in R]))[0]
        qt[tm] = predict_full(experts, judges, X[tm])
        res["final"] = gates(R, qt, cut, nreal, test_fake_fields, a.tag)
        cal = iso.predict(qt[tm]); yt = y[tm]
        res["final"]["calibration_test"] = [[f"{lo:.1f}-{hi:.1f}", int(((cal >= lo) & (cal < hi)).sum()),
                                             round(float(yt[(cal >= lo) & (cal < hi)].mean()), 3) if ((cal >= lo) & (cal < hi)).any() else None]
                                            for lo, hi in zip(np.arange(0, 1, .1), np.arange(.1, 1.01, .1))]
        np.save(os.path.join(HERE, "results", f"{a.tag}_test.npy"), qt)
        if a.save:
            import joblib
            names = [B.NAMES[i] for i in B.USED]
            joblib.dump(dict(kind="v19", version=a.tag, experts=experts, judges=judges, names=names, used_columns=B.USED,
                             all_names=B.NAMES, stack_features=True, calibrator=iso, cut=cut, res=res),
                        os.path.join(HERE, "results", f"{a.tag}_model.joblib"))
    json.dump(res, open(os.path.join(HERE, "results", f"{a.tag}.json"), "w"), indent=1, default=str)
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
