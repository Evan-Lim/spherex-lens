"""Brightness-change vs shift decomposition of the difference stamp.

If the source truly changed brightness, D ~ alpha * star.
If the two epochs are slightly misaligned, D ~ shift . grad(star).
Least-squares fit D = alpha*M + bx*dM/dx + by*dM/dy + c over the inner disc,
M = mean of the two epoch stamps (noise units, asinh undone)."""
import numpy as np

PHYS2 = ("dc_alpha", "dc_shift_px", "dc_flux_share", "dc_r2_full", "dc_r2_flux", "dc_r2_shift", "dc_resid_frac")
_yy, _xx = np.mgrid[-10:11, -10:11]
_inner = np.hypot(_yy, _xx) <= 5.5


def _r2(D, Xs):
    beta, *_ = np.linalg.lstsq(Xs, D, rcond=None)
    res = D - Xs @ beta
    return beta, 1 - (res ** 2).sum() / max(((D - D.mean()) ** 2).sum(), 1e-9), res


def physics2(stamps):
    st = 3.0 * np.sinh(stamps.astype(np.float32))
    out = np.zeros((len(st), len(PHYS2)), np.float32)
    for i in range(len(st)):
        a, b, D = st[i, 0], st[i, 1], st[i, 2]
        M = 0.5 * (a + b)
        gy, gx = np.gradient(M)
        d = D[_inner]; m = M[_inner]; one = np.ones_like(m)
        Xf = np.column_stack([m, gx[_inner], gy[_inner], one])
        beta, r2f, res = _r2(d, Xf)
        _, r2a, _ = _r2(d, np.column_stack([m, one]))
        _, r2s, _ = _r2(d, np.column_stack([gx[_inner], gy[_inner], one]))
        ef = ((beta[0] * m) ** 2).sum()
        es = ((beta[1] * gx[_inner] + beta[2] * gy[_inner]) ** 2).sum()
        out[i] = [beta[0], np.hypot(beta[1], beta[2]), ef / (ef + es + 1e-9), r2f, r2a, r2s,
                  np.sqrt((res ** 2).sum() / max((d ** 2).sum(), 1e-9))]
    return np.nan_to_num(out)


def decomp(stamps):
    """Signed decomposition per stamp: [alpha, bx, by, r2_flux]."""
    st = 3.0 * np.sinh(stamps.astype(np.float32))
    out = np.zeros((len(st), 4), np.float32)
    for i in range(len(st)):
        a, b, D = st[i, 0], st[i, 1], st[i, 2]
        M = 0.5 * (a + b)
        gy, gx = np.gradient(M)
        d = D[_inner]; m = M[_inner]; one = np.ones_like(m)
        beta, _, _ = _r2(d, np.column_stack([m, gx[_inner], gy[_inner], one]))
        _, r2a, _ = _r2(d, np.column_stack([m, one]))
        out[i] = [beta[0], beta[1], beta[2], r2a]
    return np.nan_to_num(out)
