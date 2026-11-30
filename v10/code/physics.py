"""Physical "real change vs glitch" measures from the difference-image layer.

A real change leaves a one-signed, star-shaped residual; misregistration or
PSF-width mismatch leaves a zero-sum pattern (dipole or ring)."""
import numpy as np

PHYS = ("d_net_ratio", "d_core_ratio", "d_ring_ratio", "d_psf_corr", "d_peak_offset", "d_neg_frac")
_yy, _xx = np.mgrid[-10:11, -10:11]
_r = np.hypot(_yy, _xx)
_psf = np.exp(-_r ** 2 / (2 * 1.6 ** 2))
_psf /= np.sqrt((_psf ** 2).sum())


def physics(stamps):
    D = 3.0 * np.sinh(stamps[:, 2].astype(np.float32))          # difference, noise units
    core = _r <= 2.5
    ring = (_r > 2.5) & (_r <= 5.5)
    inner = _r <= 5.5
    net = (D * inner).sum((1, 2))
    tot = (np.abs(D) * inner).sum((1, 2)) + 1e-6
    c = (D * core).sum((1, 2))
    rg = (D * ring).sum((1, 2))
    sgn = np.sign(c + 1e-9)
    corr = (D * _psf).sum((1, 2)) / (np.sqrt((D[:, inner] ** 2).sum(1)) + 1e-6)
    a = np.abs(D) * inner
    idx = a.reshape(len(a), -1).argmax(1)
    py, px = np.unravel_index(idx, (21, 21))
    off = np.hypot(py - 10, px - 10)
    neg = ((np.sign(D) != sgn[:, None, None]) * np.abs(D) * inner).sum((1, 2)) / tot
    return np.column_stack([net / tot, c / (np.abs(D) * core).sum((1, 2)).clip(1e-6),
                            rg * sgn / (np.abs(c) + 1e-6), corr * sgn, off, neg]).astype(np.float32)
