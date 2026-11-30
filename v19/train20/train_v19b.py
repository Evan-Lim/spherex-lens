"""v19b: v18's full training data (co-add simulations + Track-4 labelled stars, exactly as v17a builds them)
PLUS the website-mode data (A4 labelled changes through the website path, C1 empty-sky fakes, A2 planted).

Data-centric: add data, never drop it.  One group per sky patch / field shared by its old and website-mode
rows (so a star is never in train and test at once); GroupKFold(6) outer x 3 inner, experts all/move/var ->
5-seed judge (train_v19.fit_predict).  Weights: each source gets a fixed share of the total (below), equal
weight per group inside a source, classes balanced overall.  Scored on the website-mode rows (what the site
sees) and on the old real rows; v18's stored score is reported next to it.
Usage (spherex-ml venv):  python train_v19b.py [--no-x] [--tag NAME] [--save]
"""
import argparse, json, os, sys
import numpy as np
from sklearn.model_selection import GroupKFold

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, r"C:/Users/User/spherex-ml/v17")
import train_v19 as T          # noqa: E402  (website-mode loader, fit_predict, report, export)
import v17a as V               # noqa: E402  (v18's data assembly)

SHARE = {"sim": 1.0, "real_old": 1.0, "real": 1.0,
         "fake": float(os.environ.get("SHARE_FAKE", 1.0)), "planted": float(os.environ.get("SHARE_PLANTED", 0.5))}
KIND = {0: "dipole", 1: "monopole", 2: "monopole_negative"}


def old_rows():
    """v18's training rows: simulations (v17a.run filter) + realexam8 labelled (catalogued_quiet -> 0)."""
    Ss = [V.load_dir(d) for d in V.SYN]
    Sd = {k: np.concatenate([q[k] for q in Ss]) for k in Ss[0]}
    keep = (Sd["y"] >= 0) & ~np.isin(Sd["src"], [2, 9, 4, 5])
    Sd = {k: v[keep] for k, v in Sd.items()}
    a = type("a", (), {"real_dir": r"C:/Users/User/spherex-ml/v18/track4/realexam8", "quiet_neg": True, "star_weight": True})()
    Rr = V.load_real(a); Rr = {k: v[Rr["y"] >= 0] for k, v in Rr.items()}
    A = {k: np.concatenate([Sd[k], Rr[k]]) for k in Sd}
    S = np.zeros(len(A["y"]), bool); S[:len(Sd["y"])] = True
    A = V.add_stamp_feats(A)
    A = V.augment_a5(A, S, np.random.default_rng(V.SEED), on=True)
    F, names = V.block(A)
    soft = V.soft_real(A, ~S)
    w = np.where(S, np.where(np.isin(A["src"], V.GLITCH), V.WG, V.WO), soft * A["sw"]).astype(np.float32)
    kind = np.array([KIND.get(int(k), "") for k in A["kind"]])
    return dict(F=F, y=A["y"].astype(int), group=np.array([str(f) for f in A["field"]]), kind=kind,
                src=np.where(S, "sim", "real_old"), w=w, names=names)


def new_rows():
    R, nreal = T.load()
    for r in R:
        r["group"] = r["group"].split(":", 1)[1]           # "P:LMC_Bar_E" / "F:Crab_M1" -> shared patch name
    return R, nreal


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--no-x", action="store_true"); ap.add_argument("--tag", default="v19b")
    ap.add_argument("--save", action="store_true"); a = ap.parse_args()
    O = old_rows(); R, nreal = new_rows()
    Fn = T.arr(R, "F"); Xn = T.arr(R, "X")
    nx = len(T.X_NAMES)
    Fo = O["F"] if a.no_x else np.column_stack([O["F"], np.full((len(O["F"]), nx), np.nan, np.float32)])
    Fw = Fn if a.no_x else np.column_stack([Fn, Xn])
    Xall = np.vstack([Fo, Fw]).astype(np.float32)
    y = np.r_[O["y"], [r["y"] for r in R]].astype(int)
    g = np.r_[O["group"], [r["group"] for r in R]]
    k = np.r_[O["kind"], [r["kind"] or "" for r in R]]
    src = np.r_[O["src"], [r["src"] for r in R]]
    w = np.r_[O["w"], np.ones(len(R), np.float32)].astype(np.float64)
    for s, share in SHARE.items():                    # equal weight per group inside a source, then the source share
        m = src == s
        for grp in np.unique(g[m]):
            kk = m & (g == grp); w[kk] = w[kk] / max(w[kk].sum(), 1e-12)
        if m.any():
            w[m] *= share / w[m].sum()
    w[y == 0] *= w[y == 1].sum() / w[y == 0].sum()
    w = (w / w.mean()).astype(np.float32)
    print({s: int((src == s).sum()) for s in SHARE}, "groups", len(np.unique(g)), flush=True)
    p = np.full(len(y), np.nan)
    for i, (tr, te) in enumerate(GroupKFold(6).split(Xall, y, g)):
        p[te] = T.fit_predict(Xall[tr], y[tr], w[tr], k[tr], g[tr], Xall[te], k[te])
        print("fold", i, "done", flush=True)
    nO = len(O["y"])
    res = T.report(R, nreal, p[nO:], a.tag)
    ro = O["src"] == "real_old"
    from sklearn.metrics import roc_auc_score
    res["old_real_rows"] = {"auc": round(float(roc_auc_score(O["y"][ro], p[:nO][ro])), 4),
                            "changed_kept@0.5": f"{int((p[:nO][ro & (O['y'] == 1)] >= 0.5).sum())}/{int((ro & (O['y'] == 1)).sum())}",
                            "not_changed_flagged@0.5": f"{int((p[:nO][ro & (O['y'] == 0)] >= 0.5).sum())}/{int((ro & (O['y'] == 0)).sum())}"}
    json.dump(res, open(os.path.join(HERE, "results", f"{a.tag}.json"), "w"), indent=1)
    np.save(os.path.join(HERE, "results", f"{a.tag}_oof.npy"), p)
    print(json.dumps(res, indent=1))
    if a.save:
        Rall = [dict(src=s) for s in src]
        T.save_bundle(Xall, y, w, k, g, Rall, a, 61, res)


if __name__ == "__main__":
    main()
