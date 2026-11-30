"""
Approaches B (CNN on the 4-layer stamp) and C (hybrid: stamp + 22 features),
PyTorch on the GPU.  Same 14 training fields and the same GroupKFold(5) folds
as exp_tabular.py, so OOF predictions are directly comparable / stackable.

  python exp_cnn.py cnn      # stamps only
  python exp_cnn.py hybrid   # stamps + features
"""
import os
import sys
import time

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from sklearn.model_selection import GroupKFold

import common as C

DEV = "cuda" if torch.cuda.is_available() else "cpu"
EPOCHS = int(os.environ.get("EPOCHS", "30"))
SEEDS = int(os.environ.get("SEEDS", "1"))
OOF = os.path.join(C.HERE, "oof")
os.makedirs(OOF, exist_ok=True)


def d4(x, k, flip):
    """One of the 8 rotations/reflections (sky orientation carries no label)."""
    x = torch.rot90(x, k, dims=(-2, -1))
    return torch.flip(x, dims=(-1,)) if flip else x


class Net(nn.Module):
    def __init__(self, n_feat=0, width=48, drop=0.3):
        super().__init__()
        w = width

        def blk(i, o):
            return nn.Sequential(nn.Conv2d(i, o, 3, padding=1), nn.BatchNorm2d(o), nn.GELU(),
                                 nn.Conv2d(o, o, 3, padding=1), nn.BatchNorm2d(o), nn.GELU())
        self.b1, self.b2, self.b3 = blk(4, w), blk(w, 2 * w), blk(2 * w, 4 * w)
        self.n_feat = n_feat
        head_in = 4 * w * 2 + (64 if n_feat else 0)
        if n_feat:
            self.f = nn.Sequential(nn.Linear(n_feat, 128), nn.GELU(), nn.Dropout(drop),
                                   nn.Linear(128, 64), nn.GELU())
        self.head = nn.Sequential(nn.Dropout(drop), nn.Linear(head_in, 128), nn.GELU(),
                                  nn.Dropout(drop), nn.Linear(128, 1))

    def forward(self, s, f=None):
        x = self.b1(s)                                   # 21x21
        x = self.b2(F.max_pool2d(x, 2))                  # 10x10
        x = self.b3(F.max_pool2d(x, 2))                  # 5x5
        centre = x[:, :, 2, 2]                           # the detection pixel
        pooled = x.mean(dim=(-2, -1))
        z = [centre, pooled]
        if self.n_feat:
            z.append(self.f(f))
        return self.head(torch.cat(z, 1)).squeeze(1)


def prep_features(Xtr, Xte):
    mu = np.nanmedian(Xtr, 0)
    sd = np.nanstd(Xtr, 0)
    sd[~np.isfinite(sd) | (sd == 0)] = 1.0
    mu[~np.isfinite(mu)] = 0.0

    def tf(X):
        miss = ~np.isfinite(X)
        Z = np.where(miss, 0.0, (X - mu) / sd)
        Z = np.clip(Z, -8, 8)
        return np.concatenate([Z, miss.astype(np.float32)], 1).astype(np.float32)
    return tf(Xtr), tf(Xte)


def fit_predict(Str, Ftr, ytr, Ste, Fte, use_feat, seed, val_frac_fields=None):
    torch.manual_seed(seed); np.random.seed(seed)
    n_feat = Ftr.shape[1] if use_feat else 0
    net = Net(n_feat).to(DEV)
    opt = torch.optim.AdamW(net.parameters(), lr=2e-3, weight_decay=1e-3)
    steps = EPOCHS * int(np.ceil(len(ytr) / 256))
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=2e-3, total_steps=steps)
    pos_w = torch.tensor((ytr == 0).sum() / max((ytr == 1).sum(), 1), device=DEV)
    St = torch.tensor(Str, dtype=torch.float32)
    Ft = torch.tensor(Ftr, dtype=torch.float32)
    yt = torch.tensor(ytr, dtype=torch.float32)
    for ep in range(EPOCHS):
        net.train()
        perm = torch.randperm(len(yt))
        for i in range(0, len(yt), 256):
            idx = perm[i:i + 256]
            s = St[idx].to(DEV); f = Ft[idx].to(DEV); yy = yt[idx].to(DEV)
            s = d4(s, int(np.random.randint(4)), bool(np.random.randint(2)))
            s = s + 0.02 * torch.randn_like(s)                 # mild noise augmentation
            logit = net(s, f if use_feat else None)
            loss = F.binary_cross_entropy_with_logits(logit, yy, pos_weight=pos_w)
            opt.zero_grad(); loss.backward(); opt.step(); sched.step()
    net.eval()
    out = np.zeros(len(Ste))
    with torch.no_grad():
        S2 = torch.tensor(Ste, dtype=torch.float32)
        F2 = torch.tensor(Fte, dtype=torch.float32)
        for i in range(0, len(S2), 1024):
            s = S2[i:i + 1024].to(DEV); f = F2[i:i + 1024].to(DEV)
            acc = 0
            for k in range(4):                                   # test-time augmentation
                for fl in (False, True):
                    acc = acc + torch.sigmoid(net(d4(s, k, fl), f if use_feat else None))
            out[i:i + 1024] = (acc / 8).cpu().numpy()
    return out, net


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "cnn"
    use_feat = mode == "hybrid"
    d = C.load(include_band_null=os.environ.get("BAND_NULL", "1") == "1")
    train_f, test_f = C.split_fields(d["field"])
    m = C.trainable(d) & np.isin(d["field"], train_f)
    S = d["stamps"][m].astype(np.float32)
    X, y, g = d["X"][m], d["y"][m].astype(int), d["field"][m]
    kind, src = d["kind"][m], d["src"][m]
    folds = list(GroupKFold(n_splits=5).split(X, y, g))
    t0 = time.time()
    p = np.zeros(len(y))
    for fi, (tr, te) in enumerate(folds):
        Ftr, Fte = prep_features(X[tr], X[te])
        acc = np.zeros(len(te))
        for sd in range(SEEDS):
            pr, _ = fit_predict(S[tr], Ftr, y[tr], S[te], Fte, use_feat, C.SEED + 17 * sd)
            acc += pr
        p[te] = acc / SEEDS
        print(f"  fold {fi + 1}/5 done ({time.time() - t0:.0f}s)", flush=True)
    name = f"nn_{mode}" + (f"_s{SEEDS}" if SEEDS > 1 else "")
    r = C.report(y, p, kind, src)
    r["epochs"] = EPOCHS; r["seeds"] = SEEDS
    C.save(name, r)
    np.save(os.path.join(OOF, f"{name}.npy"), p)
    print(f"{name:14s} ({time.time() - t0:.0f}s)", C.short(r), flush=True)


if __name__ == "__main__":
    main()
