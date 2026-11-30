"""v19 engineered features (audit E1-E4)."""
import numpy as np
from astropy.io import fits
from astropy.wcs import WCS

from spherexlens.eval import harness
from spherexlens.ml import v19feat

RA, DEC, N = 150.0, 2.0, 80


def _cutout(path, crpa, det=1):
    w = WCS(naxis=2)
    w.wcs.crpix = [N / 2, N / 2]
    w.wcs.cdelt = [-6.15 / 3600.0, 6.15 / 3600.0]
    w.wcs.crval = [RA, DEC]
    w.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    h = w.to_header()
    h["CRPIX1A"], h["CRPIX2A"], h["DETECTOR"] = crpa[0], crpa[1], det
    fits.HDUList([fits.PrimaryHDU(), fits.ImageHDU(np.zeros((N, N), "f4"), h, name="IMAGE")]).writeto(path)


def _ctx(S, gaia=(), psf_fwhm=3.6):
    return {"wcs": harness.make_target_wcs(RA, DEC, npix=N), "S": S, "psf": {"fwhm_px": psf_fwhm},
            "raw_catalogs": {"gaia": list(gaia), "wise": []}}


def test_wavelength_mismatch_grows_when_the_visits_sit_at_different_detector_rows(tmp_path):
    a, b, c = str(tmp_path / "a.fits"), str(tmp_path / "b.fits"), str(tmp_path / "c.fits")
    _cutout(a, (-1000.0, -1000.0)); _cutout(b, (-1000.0, -1000.0)); _cutout(c, (-1000.0, -1400.0))
    S = np.zeros((N, N))
    d = [{"kind": "monopole", "pos": (40, 40), "snr": 8.0}]
    same = v19feat.extra(d, _ctx(S), {1: [{"path": a}], 2: [{"path": b}]}, 1, 2)
    moved = v19feat.extra(d, _ctx(S), {1: [{"path": a}], 2: [{"path": c}]}, 1, 2)
    i = v19feat.NAMES.index("e1_dlnlam_max")
    assert same[0, i] == 0.0
    assert moved[0, i] > 0.005                      # 400 detector rows apart along the filter gradient


def test_ring_noise_mover_shape_and_bright_star_halo():
    rng = np.random.default_rng(0)
    S = rng.normal(0, 2.0, (N, N))                   # locally noisier than unit
    S[40, 40], S[40, 44] = 10.0, -5.0
    dets = [{"kind": "dipole", "pos_plus": (40, 40), "pos_minus": (40, 44), "snr": 10.0}]
    bright = {"ra": RA, "dec": DEC, "gmag": 3.0, "bpmag": 3.5, "rpmag": 2.5}
    X = v19feat.extra(dets, _ctx(S, gaia=[bright]), {}, 1, 2)[0]
    get = lambda n: X[v19feat.NAMES.index(n)]
    assert 1.6 < get("e2_s_ring_mad") < 2.4
    assert get("e3_sep_over_fwhm") == np.float32(4 / 3.6)
    assert get("e3_opposite_peak") >= 5.0
    assert get("e4_bright_r_over_mask") < 0.5 and get("e4_bright_mag") == 3.0
    assert get("e1_bprp") == 1.0


def test_no_detections_gives_an_empty_block():
    assert v19feat.extra([], _ctx(np.zeros((N, N))), {}, 1, 2).shape == (0, len(v19feat.NAMES))
