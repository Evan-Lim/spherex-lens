"""Fit OGLE I-band light curves of in-patch stars -> track6/ogle/lcfits.json (used by ogle_predict.py).
pulsators: Fourier series (order 6; dSct 3) at refined period, epoch = catalogue T0
eclipsing: Fourier series order up to 24 (chosen by BIC)
LPV (Mira/SRV): P1 refined from the light curve, 2 harmonics + secondary/tertiary catalogue periods as plain sinusoids, fitted to the most
recent <=3000 d of data; phase jitter 0.1 (Mira) / 0.25 (SRV) cycles added to the formal period-error term."""
import os, glob, json, numpy as np, pandas as pd
T6 = 'C:/Users/User/spherex-ml/v18/track6'
S = pd.read_csv(f'{T6}/ogle/ogle_in_patches_stars.csv', low_memory=False).drop_duplicates('ident').set_index('ident')
fits = {}


def load(ident):
    parts = []
    for src in ('o3', 'o4'):
        p = f'{T6}/ogle/lc/{ident}__{src}.dat'
        if os.path.exists(p) and os.path.getsize(p) > 50:
            try:
                a = np.loadtxt(p, usecols=(0, 1, 2), ndmin=2)
            except Exception:
                continue
            if len(a) == 0:
                continue
            a[:, 0] = np.where(a[:, 0] > 2400000, a[:, 0] - 2450000, a[:, 0])
            parts.append((src, a))
    return parts


def design(t, P, T0, order, extra=()):
    ph = (t - T0) / P
    cols = [np.ones_like(t)]
    for k in range(1, order + 1):
        cols += [np.cos(2 * np.pi * k * ph), np.sin(2 * np.pi * k * ph)]
    for Pe in extra:
        phe = (t - T0) / Pe
        cols += [np.cos(2 * np.pi * phe), np.sin(2 * np.pi * phe)]
    return np.vstack(cols).T


def lsq(t, m, w, P, T0, order, extra=(), offsets=None):
    X = design(t, P, T0, order, extra)
    if offsets is not None:
        X = np.hstack([X, offsets])
    Wsq = np.sqrt(w)
    c, *_ = np.linalg.lstsq(X * Wsq[:, None], m * Wsq, rcond=None)
    res = m - X @ c
    return c, res, X


def clip_fit(t, m, e, P, T0, order, extra=(), offsets=None, it=3):
    keep = np.ones(len(t), bool)
    for _ in range(it):
        w = 1 / np.maximum(e[keep], 0.003) ** 2
        c, res, X = lsq(t[keep], m[keep], w, P, T0, order, extra, None if offsets is None else offsets[keep])
        full = m - (np.hstack([design(t, P, T0, order, extra), offsets]) if offsets is not None else design(t, P, T0, order, extra)) @ c
        s = 1.4826 * np.median(np.abs(full[keep] - np.median(full[keep])))
        newk = np.abs(full) < max(4 * s, 0.02)
        if newk.sum() == keep.sum():
            break
        keep = newk & (np.abs(full) < 1.0)
    return c, full, keep


for ident, r in S.iterrows():
    parts = load(ident)
    if not parts:
        continue
    t = np.concatenate([a[:, 0] for _, a in parts]); m = np.concatenate([a[:, 1] for _, a in parts]); e = np.concatenate([a[:, 2] for _, a in parts])
    srcid = np.concatenate([[i] * len(a) for i, (_, a) in enumerate(parts)])
    ok = np.isfinite(t) & np.isfinite(m) & (m > 5) & (m < 25)
    t, m, e, srcid = t[ok], m[ok], e[ok], srcid[ok]
    if len(t) < 30:
        continue
    cat = r.catalog; typ = r.ogle_type
    P0 = r.period
    if not np.isfinite(P0) or P0 <= 0:
        continue
    T0 = r.epoch if np.isfinite(r.epoch) else float(np.round(np.median(t)))
    base = t.max() - t.min()
    offsets = None
    if len(parts) > 1:
        offsets = np.vstack([(srcid == i).astype(float) for i in range(1, len(parts))]).T
    rec = dict(ok=False, ident=ident, n=int(len(t)), t_first=float(t.min()), t_last=float(t.max()), sources=[s for s, _ in parts])
    try:
        if cat == 'lpv':
            # LPV: use most recent <=3000 d
            sel = t > t.max() - 3000
            tt, mm, ee = t[sel], m[sel], e[sel]
            off = None
            if offsets is not None:
                off = offsets[sel]
                if off.sum() == 0 or off.sum() == len(off):
                    off = None
            extra = [x for x in (r.P2, r.P3) if np.isfinite(x) and x > 0 and abs(x / P0 - 1) > 0.05]
            # refine P1 on the full light curve (offset-corrected not needed for grid search coarse)
            grid = P0 * (1 + np.linspace(-0.05, 0.05, 201))
            chi = []
            for P in grid:
                c, res, _ = lsq(t, m, 1 / np.maximum(e, 0.003) ** 2, P, T0, 2, (), offsets)
                chi.append(np.sum(res ** 2))
            chi = np.array(chi); Pbest = grid[np.argmin(chi)]
            order = 2 if typ == 'Mira' else 1
            c, full, keep = clip_fit(tt, mm, ee, Pbest, T0, order, extra, off)
            nF = 1 + 2 * order
            rec.update(model=f'lc_fourier_LPV(order{order}+{len(extra)}extra,last3000d)', P=float(Pbest), T0=float(T0), m0=float(c[0]),
                       a=[float(x) for x in c[1:nF:2]], b=[float(x) for x in c[2:nF:2]],
                       extra=[dict(P=float(Pe), a=float(c[nF + 2 * i]), b=float(c[nF + 2 * i + 1])) for i, Pe in enumerate(extra)],
                       sigP=float(Pbest ** 2 * 0.05 / base), tref=float(tt.max()), jitter_phase=0.1 if typ == 'Mira' else 0.25,
                       rms=float(np.std(full[keep])), P_catalog=float(P0))
        else:
            order = 3 if cat == 'dsct' else 6
            if cat == 'ecl':
                best = None
                for order_try in (4, 8, 12, 16, 20, 24):
                    c, full, keep = clip_fit(t, m, e, P0, T0, order_try, (), offsets)
                    n = keep.sum(); bic = n * np.log(np.mean(full[keep] ** 2)) + (2 * order_try + 1) * np.log(n)
                    if best is None or bic < best[0]:
                        best = (bic, order_try)
                order = best[1]; Pbest = P0
            else:
                dP = r.period_err if np.isfinite(r.period_err) and r.period_err > 0 else 1e-6 * P0
                grid = P0 + np.linspace(-5, 5, 41) * dP
                chi = []
                for P in grid:
                    c, res, _ = lsq(t, m, 1 / np.maximum(e, 0.003) ** 2, P, T0, order, (), offsets)
                    chi.append(np.sum(res ** 2))
                Pbest = grid[int(np.argmin(chi))]
            c, full, keep = clip_fit(t, m, e, Pbest, T0, order, (), offsets)
            nF = 1 + 2 * order
            dP = r.period_err if np.isfinite(r.period_err) and r.period_err > 0 else Pbest ** 2 * 0.01 / base
            rec.update(model=f'lc_fourier(order{order})', P=float(Pbest), T0=float(T0), m0=float(c[0]),
                       a=[float(x) for x in c[1:nF:2]], b=[float(x) for x in c[2:nF:2]], sigP=float(dP), tref=float(np.median(t)),
                       jitter_phase=0.0, rms=float(np.std(full[keep])), P_catalog=float(P0))
        rec['ok'] = True
    except Exception as ex:
        rec['err'] = str(ex)
    fits[ident] = rec
json.dump(fits, open(f'{T6}/ogle/lcfits.json', 'w'))
F = pd.DataFrame(fits.values())
print('fitted', F.ok.sum(), 'of', len(F)); print(F.groupby(F.model.astype(str).str.slice(0, 18)).agg(n=('ident', 'size'), rms=('rms', 'median')))
