"""Audit fixes in the evaluation (2026-11-25): website-mode null test (P3), fake candidates counted
as the website presents them (P1), S/N measured in the difference map (P5), findable vs
below-resolution planted sources (P6)."""
import json

import numpy as np
import pytest
from astropy.io import fits
from astropy.wcs import WCS

from spherexlens.eval import harness, injection, null_test

RA, DEC = 150.0, 2.0


def _cutout(path, rng, npix=80, sigma=1.0):
    w = WCS(naxis=2)
    w.wcs.crpix = [npix / 2, npix / 2]
    w.wcs.cdelt = [-3.0 / 3600.0, 3.0 / 3600.0]
    w.wcs.crval = [RA, DEC]
    w.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    hdr = w.to_header()
    fits.HDUList([fits.PrimaryHDU(),
                  fits.ImageHDU(rng.normal(0, sigma, (npix, npix)).astype("f4"), hdr, name="IMAGE"),
                  fits.ImageHDU(np.zeros((npix, npix), "i4"), hdr, name="FLAGS"),
                  fits.ImageHDU(np.full((npix, npix), sigma ** 2, "f4"), hdr, name="VARIANCE")]
                 ).writeto(path, overwrite=True)


@pytest.fixture
def two_band_cache(tmp_path):
    """Epoch 1: 2 exposures in D1 and 2 in D4; epoch 2: the same."""
    rng = np.random.default_rng(5)
    paths, sources = [], []
    i = 0
    for epoch in (1, 2):
        for det in (1, 4):
            for _ in range(2):
                p = str(tmp_path / f"level2_x{i}_1D{det}_spx_cut.fits")
                _cutout(p, rng)
                paths.append(p)
                sources.append({"path": p, "epoch": epoch, "band": f"SPHEREx-D{det}",
                                "mjd": 60000.0 + (0 if epoch == 1 else 200) + i * 0.01, "obs_id": f"o{i}"})
                i += 1
    meta = {"meta": {"ra": RA, "dec": DEC}, "paths": paths, "epochs": [s["epoch"] for s in sources],
            "sources": sources, "catalogs": {}}
    with open(tmp_path / "Two_meta.json", "w") as f:
        json.dump(meta, f)
    return str(tmp_path)


def test_website_null_halves_every_band_and_coadds_across_bands(two_band_cache):
    field = harness.load_field(two_band_cache, "Two", npix=80)
    seen = []
    res = null_test.run_null_test(field, n_splits=2, sigma=5.0, seed=1, mode="website",
                                  on_realisation=lambda r, key: seen.append((key, r["n_a"], r["n_b"])))
    assert res["mode"] == "website"
    assert seen and all(key[1] == "all" and na == 2 and nb == 2 for key, na, nb in seen)
    assert {k[0][0] for k in seen} == {1, 2}


def test_band_mode_still_available(two_band_cache):
    field = harness.load_field(two_band_cache, "Two", npix=80)
    res = null_test.run_null_test(field, n_splits=1, sigma=5.0, seed=1, mode="band")
    assert res["mode"] == "band" and len(res["realisations"]) == 4         # 2 epochs x 2 bands


def test_new_categories_match_what_the_website_presents_as_new():
    assert set(null_test.NEW_CATEGORIES) == {"CANDIDATE", "KNOWN_STATIC_CHANGED", "POSSIBLE_UNKNOWN_ASTEROID"}


def test_summary_reports_fakes_by_category():
    res = {"target": "T", "npix": 10, "pixscale": 3.0, "skipped": [], "mode": "website",
           "realisations": [{"n_false": 3, "n_false_candidates": 2, "valid_npix": 100, "peaks": [],
                             "n_false_by_category": {"KNOWN_STATIC_CHANGED": 2, "BRIGHT_STAR_ARTEFACT": 1}}]}
    s = null_test.summarise([res], n_boot=10)
    assert s["candidate_false_alarms_per_field"] == 2.0
    assert s["false_alarms_per_field_by_category"] == {"BRIGHT_STAR_ARTEFACT": 1.0, "KNOWN_STATIC_CHANGED": 2.0}
    assert s["mode"] == "website"


def test_dipole_lobe_fraction_physics():
    f = injection.dipole_lobe_fraction
    assert f(0.0, 3.6) == pytest.approx(0.0, abs=1e-6)
    assert f(30.0, 3.6) == pytest.approx(1.0, abs=1e-3)              # fully separated lobes
    assert f(0.5, 3.6) < f(1.0, 3.6) < f(2.0, 3.6) < f(4.0, 3.6)     # grows with the shift
    assert f(0.5, 3.6) == pytest.approx(2 * f(0.25, 3.6), rel=0.05)  # ~linear when small


def test_cell_classes():
    cls = lambda **c: injection.cell_class(dict({"snr": 10, "mu": 0, "category": "brightening"}, **c),
                                           dt_years=0.5, pixscale=3.0, fwhm_px=3.6, sigma_thresh=6.0)
    assert cls(snr=3) == "below_threshold"
    assert cls(category="mover", snr=3, mu=20) == "below_threshold"
    assert cls(category="mover", mu=2) == "below_resolution"        # 0.33 px shift: lobes cancel
    assert cls(category="mover", snr=20, mu=20) == "findable"        # 3.3 px shift, bright
    assert cls() == "findable"


def test_merge_pools_each_fields_own_classes():
    a = {"grid": [{"category": "brightening", "snr": 10, "mu": 0, "n": 10, "n_recovered": 9}],
         "by_class": {"findable": {"n": 10, "n_recovered": 9}}, "psf_model": "epsf"}
    b = {"grid": [{"category": "mover", "snr": 10, "mu": 5, "n": 10, "n_recovered": 1}],
         "by_class": {"below_resolution": {"n": 10, "n_recovered": 1}}, "psf_model": "epsf"}
    m = injection.merge([a, b])
    assert m["recall_findable"] == 0.9
    assert m["by_class"]["below_resolution"]["recall"] == 0.1
    assert m["recall_overall"] == 0.5


def test_smap_mode_makes_planted_snr_read_true_in_the_difference_map():
    rng = np.random.default_rng(7)
    n = 120
    img1, img2 = rng.normal(0, 1.0, (n, n)), rng.normal(0, 1.0, (n, n))
    sig = 1.5
    psf = {"stamp": harness.gaussian_stamp(sig), "sigma_px": sig, "fwhm_px": 2.3548 * sig, "model": "gaussian"}
    seen = []

    def on_run(dets, D, S, srcs):
        for s in srcs:
            y, x = int(round(s["y"])), int(round(s["x"]))
            seen.append(float(np.nanmax(S[y - 1:y + 2, x - 1:x + 2])))

    out = injection.run_strict_injection(img1, img2, 1.0, 1.0, psf=psf, snr_grid=[10], categories=("brightening",),
                                         n_trials=24, seed=3, dt_years=0.5, pixscale=3.0, snr_mode="smap",
                                         on_run=on_run, margin=10, min_sep=15)
    assert out.get("smap_response", 0) > 0
    assert out["snr_definition"].startswith("signal the planted source produces")
    assert 8.0 <= float(np.median(seen)) <= 12.0


def test_valid_mask_allows_partly_lost_bands_up_to_the_limit():
    nm = np.ones((10, 10))
    exc = np.zeros((10, 10), int); exc[0, 0] = 2; exc[1, 1] = 4
    v0 = harness.valid_mask([nm, nm], exc, max_excluded=0)
    v3 = harness.valid_mask([nm, nm], exc, max_excluded=3)
    assert not v0[0, 0] and v3[0, 0] and not v3[1, 1]


def test_summary_reports_fakes_after_the_model_check():
    res = {"target": "T", "npix": 10, "pixscale": 3.0, "skipped": [], "mode": "website",
           "realisations": [{"n_false": 4, "n_false_candidates": 3, "n_false_candidates_model": 1, "valid_npix": 100,
                             "peaks": [], "n_false_by_category": {"KNOWN_STATIC_CHANGED": 3}}]}
    s = null_test.summarise([res], n_boot=10)
    assert s["candidate_false_alarms_per_field"] == 3.0
    assert s["candidate_false_alarms_per_field_after_model"] == 1.0
