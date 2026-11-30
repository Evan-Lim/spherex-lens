"""v19 real/bogus model (the default since 30 Nov 2026): NumPy-only serving, exact parity with training,
its own tiers, and the model page / metrics describing it."""
import json
import os
import unittest
from unittest import mock

import numpy as np

import config
from spherexlens.ml import paths, serve, v18

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "ml_v19_parity.npz")
VERSION = "rb-v19-2026.11.30"


def _bundle():
    import joblib
    return joblib.load(os.path.join(paths.model_dir(), config.ML_V19_FILE))


def _only_numpy(o):
    if isinstance(o, dict):
        return all(_only_numpy(v) for v in o.values())
    if isinstance(o, (list, tuple)):
        return all(_only_numpy(v) for v in o)
    return isinstance(o, (np.ndarray, str, int, float, bool, type(None)))


class TestV19(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = _bundle()
        cls.fx = np.load(FIX)          # 300 locked-test rows: full 78-input vectors + the training run's scores

    def test_default_model_is_v19(self):
        latest = json.load(open(os.path.join(paths.model_dir(), "LATEST.json")))
        self.assertEqual(latest["version"], VERSION)
        self.assertEqual(latest["model"], config.ML_V19_FILE)
        self.assertTrue(os.path.exists(os.path.join(paths.model_dir(), latest["json"])))
        for mode in ("latest", "v19"):
            with mock.patch.object(config, "ML_MODEL", mode):
                b = serve.load_model(force=True)
            self.assertEqual(b["kind"], "v19", mode)
            self.assertEqual(b["version"], VERSION, mode)

    def test_bundle_is_numpy_only(self):
        self.assertTrue(_only_numpy(self.b), "the website must not need LightGBM to serve v19")
        self.assertEqual(len(self.b["judges"]), 5)
        self.assertEqual(self.b["expert_order"], ["all", "move", "var"])
        self.assertEqual(len(self.b["all_names"]), 78)
        self.assertEqual(len(self.b["used_columns"]), len(self.b["feature_names"]))
        self.assertTrue(self.b["stack_features"])

    def test_scores_match_training_exactly(self):
        F = self.fx["F"][:, self.b["used_columns"]]
        p, _ = v18.predict(self.b, F)
        ok = np.isfinite(self.fx["p"])
        self.assertLess(float(np.max(np.abs(p[ok] - self.fx["p"][ok]))), 1e-6)

    def test_needs_the_red_blue_stacks(self):
        self.assertIn("blue", config.DETECTION_STACKS)
        self.assertIn("red", config.DETECTION_STACKS)

    def test_tiers_come_from_the_bundle(self):
        t = self.b["tiers"]
        self.assertAlmostEqual(t["candidate"], 0.755)
        self.assertEqual(v18.tier(0.80, t), "candidate")
        self.assertEqual(v18.tier(0.60, t), "review")
        self.assertEqual(v18.tier(0.30, t), "low")
        self.assertAlmostEqual(serve.agree_cut(self.b), 0.755)
        self.assertAlmostEqual(serve.agree_cut({"kind": "v1"}), float(config.ML_AGREE_CUT))

    def test_model_check_uses_the_bundle_cut(self):
        d = [{"category": "CANDIDATE", "ml": {"real_bogus": 0.70}}, {"category": "CANDIDATE", "ml": {"real_bogus": 0.80}}]
        c = serve.model_check(d, mode="shadow", cut=serve.agree_cut(self.b))
        self.assertEqual((c["agrees"], c["disagrees"]), (1, 1))

    def test_model_page_and_metrics_describe_v19(self):
        """/api/model and the metrics 'classifier' block read the card LATEST.json names."""
        from spherexlens.eval import metrics
        from spherexlens.routes import metrics as routes
        card = routes.get_model()
        self.assertEqual(card["version"], VERSION)
        self.assertIn(VERSION, card.get("model_card_markdown", ""))
        block = metrics.classifier_block()
        self.assertEqual(block["model_version"], VERSION)
        for k in ("precision", "recall", "pr_auc", "ci95", "confusion"):
            self.assertIn(k, block)

    def test_unmeasurable_rows_get_nan(self):
        F = np.full((2, len(self.b["feature_names"])), np.nan, np.float32)
        p, _ = v18.predict(self.b, F)
        self.assertTrue(np.all(np.isnan(p)))


if __name__ == "__main__":
    unittest.main()
