"""
Approach D: combine models from their out-of-fold predictions.

  * leaderboard of every OOF file in ./oof
  * simple averages of the top models (prob and rank averages)
  * stacking: logistic regression on [logit(p_i)..., kind one-hot], fitted with
    an inner GroupKFold so its own OOF is honest
"""
import glob
import itertools
import os

import numpy as np
from scipy.stats import rankdata
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold

import common as C

OOF = os.path.join(C.HERE, "oof")


def logit(p):
    p = np.clip(p, 1e-5, 1 - 1e-5)
    return np.log(p / (1 - p))


def main():
    y = np.load(os.path.join(OOF, "y.npy")); kind = np.load(os.path.join(OOF, "kind.npy"))
    src = np.load(os.path.join(OOF, "src.npy")); g = np.load(os.path.join(OOF, "field.npy"))
    preds = {os.path.basename(p)[:-4]: np.load(p)
             for p in sorted(glob.glob(os.path.join(OOF, "*.npy")))
             if os.path.basename(p)[:-4] not in ("y", "kind", "src", "field")}
    preds = {k: v for k, v in preds.items() if len(v) == len(y)}

    def score(p):
        r = C.report(y, p, kind, src)
        worst = min((r.get(k) or {}).get("pr_auc") or 0 for k in ("dipole", "monopole", "monopole_negative"))
        return worst, r

    board = []
    for name, p in preds.items():
        w, r = score(p)
        board.append((w, name, r))
    cands = [n for _, n, _ in sorted(board, reverse=True) if "shortcut" not in n][:5]
    for k in (2, 3):
        for combo in itertools.combinations(cands, k):
            avg = np.mean([preds[c] for c in combo], 0)
            w, r = score(avg)
            board.append((w, "avg(" + "+".join(combo) + ")", r))
            rk = np.mean([rankdata(preds[c]) / len(y) for c in combo], 0)
            w, r = score(rk)
            board.append((w, "rankavg(" + "+".join(combo) + ")", r))

    # stacking with honest inner CV
    base = cands[:4]
    Z = np.column_stack([logit(preds[c]) for c in base] +
                        [(kind == k).astype(float) for k in (0, 1, 2)] +
                        [logit(preds[c]) * (kind == k) for c in base[:2] for k in (0, 1, 2)])
    ps = np.zeros(len(y))
    for tr, te in GroupKFold(5).split(Z, y, g):
        lr = LogisticRegression(C=1.0, max_iter=2000, class_weight="balanced").fit(Z[tr], y[tr])
        ps[te] = lr.predict_proba(Z[te])[:, 1]
    w, r = score(ps)
    board.append((w, "stack(" + "+".join(base) + ")", r))
    np.save(os.path.join(OOF, "stack.npy"), ps)

    board.sort(key=lambda t: -t[0])
    lines = [f"{w:.4f}  {n[:70]:70s}  {C.short(r)}" for w, n, r in board]
    with open(os.path.join(C.RES, "leaderboard.txt"), "w") as f:
        f.write("worst-kind PR-AUC | model | details\n" + "\n".join(lines))
    print("worst-kind PR-AUC | model")
    for l in lines[:25]:
        print(l)


if __name__ == "__main__":
    main()
