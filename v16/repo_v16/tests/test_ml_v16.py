"""Optional v16 real/bogus model (SPHEREX_ML_MODEL=v16): off by default, NumPy-only serving."""
import os
import unittest
from unittest import mock

import numpy as np

import config
from spherexlens.ml import paths, serve, v16


def _bundle():
    import joblib
    return joblib.load(os.path.join(paths.model_dir(), config.ML_V16_FILE))


def _ctx(seed=0, change=0.0):
    """A small two-epoch field: noise, a few stars, one star changing by `change`."""
    from step2_coadd import make_target_wcs
    rng = np.random.default_rng(seed)
    n = 180
    yy, xx = np.mgrid[0:n, 0:n]
    stars = [(40, 50, 400.0), (120, 60, 900.0), (90, 140, 250.0), (60, 110, 600.0), (150, 150, 300.0)]
    def img(scale_last):
        a = rng.normal(0, 1.0, (n, n))
        for k, (y, x, f) in enumerate(stars):
            g = f * (1 + (scale_last if k == 2 else 0.0))
            a += g * np.exp(-((yy - y) ** 2 + (xx - x) ** 2) / (2 * 1.5 ** 2)) / (2 * np.pi * 1.5 ** 2)
        return a
    a, b = img(0.0), img(change)
    D = b - a
    S = D / np.sqrt(2.0)
    nm = {1: np.ones((n, n)), 2: np.ones((n, n))}
    return {"stacks": {1: a, 2: b}, "noise_maps": nm, "epoch_order": [1, 2], "D": D, "S": S,
            "wcs": make_target_wcs(150.0, 2.0), "ra": 150.0, "dec": 2.0, "epoch_mjd": {1: 60900.0, 2: 61100.0},
            "raw_catalogs": {"gaia": [], "wise": [], "vsx": []}, "npix": n, "pixscale_arcsec": 3.0}


class V16Tests(unittest.TestCase):
    def test_default_model_is_unchanged(self):
        with mock.patch.object(config, "ML_MODEL", ""):
            b = serve.load_model(force=True)
        self.assertIsNotNone(b)
        self.assertNotEqual(b.get("kind"), "v16")

    def test_bundle_shapes_and_probabilities(self):
        b = _bundle()
        self.assertEqual(b["kind"], "v16")
        self.assertEqual(b["n_features"], len(v16.COLS) + len(v16.PHYS2) + len(v16.CTX) + len(v16.COL))
        self.assertEqual(b["n_judge"], len(v16.JUDGE_NAMES))
        X = np.random.default_rng(1).normal(size=(50, b["n_features"]))
        X[::7, 3] = np.nan                                     # missing values follow LightGBM rules
        p = v16.forest_proba(b["stage1"], X)
        self.assertTrue(np.all((p > 0) & (p < 1)))

    def test_scores_a_brightening_star_end_to_end(self):
        ctx = _ctx(change=0.6)
        det = {"kind": "monopole", "snr": 20.0, "position": [90.0, 140.0], "category": "CANDIDATE"}
        with mock.patch.object(config, "ML_MODEL", "v16"):
            b = serve.load_model(force=True)
            serve.score_detections([det], ctx, b)
        self.assertIn("ml", det)
        self.assertTrue(0.0 <= det["ml"]["real_bogus"] <= 1.0)
        self.assertEqual(det["ml"]["model_version"], "rb-v16-2026.11.15")

    def test_detection_without_image_context_gets_no_score(self):
        det = {"kind": "monopole", "snr": 20.0, "position": [90.0, 140.0]}
        with mock.patch.object(config, "ML_MODEL", "v16"):
            b = serve.load_model(force=True)
            serve.score_detections([det], {}, b)
        self.assertNotIn("ml", det)

    def tearDown(self):
        serve.load_model(force=True)          # leave the default model loaded for other tests


if __name__ == "__main__":
    unittest.main()
