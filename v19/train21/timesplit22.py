"""Target 12 (time split): does the recipe still work on LATER observations when it only learned from EARLIER ones?
Training fields only (the locked test is not touched).  Every real row gets its pair's end time (t_B of the label file).
Model E: trained on rows whose pair ends before the median end time, scored on the later rows.
Model O: GroupKFold out-of-fold scores of the same later rows (results/<oof tag>_oof.npy, trained on all times).
Both at the same steady-flag count on the later rows (v18's count there).  PASS: E finds no more than 5 points fewer
catalogued changes than O.   usage: python timesplit22.py <oof tag>"""
import glob, json, os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
OOF = sys.argv[1]; sys.argv = sys.argv[:1]
import train22 as T2                                       # noqa: E402
import a21_website as AW                                   # noqa: E402
B, T = T2.B, T2.B.T


def pair_end():
    """(patch, star_uid-or-ra key) -> pair end MJD, in train22.load() row order for real rows."""
    out = []
    labs = {}
    for f in sorted(glob.glob(os.path.join(T2.OUT, "a21_*.json"))):
        d = json.load(open(f)); patch = d["patch"]
        for r in d["rows"]:
            if r["label"] not in ("changed_real", "steady", "steady_cat", "catalogued_quiet"):
                continue
            if patch not in labs:
                L = np.load(AW.where(patch)[0], allow_pickle=True)
                labs[patch] = {str(p): float(t) for p, t in zip(L["pair"], L["t_B"])}
            out.append((patch, r["pair"], labs[patch].get(r["pair"], np.nan)))
    return out


def main():
    R, nreal, drops = T2.load()
    p_oof = np.load(os.path.join(HERE, "results", f"{OOF}_oof.npy")); assert len(p_oof) == len(R)
    # recover each real row's pair end time (load() keeps a21 order; ATLAS drops removed rows, so match by order + count)
    ends = pair_end()
    AV = T2.atlas(); j = 0; tB = np.full(len(R), np.nan)
    k = 0
    for f in sorted(glob.glob(os.path.join(T2.OUT, "a21_*.json"))):
        d = json.load(open(f)); patch = d["patch"]
        for r in d["rows"]:
            if r["label"] not in ("changed_real", "steady", "steady_cat", "catalogued_quiet"):
                continue
            t = ends[j][2]; j += 1
            key = (r["star_uid"] or "").replace(":", "_"); v = AV.get((key, patch, r["pair"]))
            if (r["label"] == "changed_real" and v == "contradicted") or (r["label"] != "changed_real" and v == "confirmed"):
                continue
            tB[k] = t; k += 1
    src = np.array([r["src"] for r in R]); te = np.array([r["test"] for r in R]); y = np.array([r["y"] for r in R])
    lab = np.array([r["label"] for r in R]); g = np.array([r["group"] for r in R]); kd = np.array([r["kind"] for r in R])
    real = (src == "real") & ~te & np.isfinite(tB)
    med = float(np.median(tB[real]))
    early, late = real & (tB < med), real & (tB >= med)
    X = np.array([r["x"] for r in R], np.float32)[:, B.USED]
    trm = early | ((src == "fake") & ~te)                  # fakes have no date: they stay in training
    w = np.zeros(len(R), np.float32); w[trm] = T2.weights([R[i] for i in np.where(trm)[0]])
    idx_tr, idx_te = np.where(trm)[0], np.where(late)[0]
    pE = np.full(len(R), np.nan)
    pE[idx_te] = T.fit_predict(X[idx_tr], y[idx_tr], w[idx_tr], kd[idx_tr], g[idx_tr], X[idx_te], kd[idx_te])
    p18 = np.array([np.nan if r["p18"] is None else r["p18"] for r in R], float)
    neg, pos = late & (y == 0), late & (y == 1) & (lab == "changed_real")
    a18 = T2.stars(R, p18, .5, neg)[0]; cs = np.round(np.arange(0.02, 0.99, 0.005), 3)
    cE = min(cs, key=lambda c: abs(T2.stars(R, pE, c, neg)[0] - a18)); cO = min(cs, key=lambda c: abs(T2.stars(R, p_oof, c, neg)[0] - a18))
    fE, fO, f18 = T2.stars(R, pE, cE, pos), T2.stars(R, p_oof, cO, pos), T2.stars(R, p18, .5, pos)
    pc = lambda t: 100 * t[0] / max(t[1], 1)
    out = dict(median_end_mjd=med, n_early=int(early.sum()), n_late=int(late.sum()), steady_flags_matched=a18,
               late_found_early_trained=list(fE), late_found_all_times=list(fO), late_found_v18=list(f18),
               drop_points=round(pc(fO) - pc(fE), 1), PASS=bool(pc(fO) - pc(fE) <= 5))
    print(json.dumps(out, indent=1))
    json.dump(out, open(os.path.join(HERE, "results", f"timesplit_{OOF}.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
