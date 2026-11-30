"""--skip-catalogs re-ingests images without touching a field's saved catalogues (audit P16)."""
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import step1_ingest

CATS = {"gaia": [{"ra": 1.0, "dec": 2.0, "gmag": 12.0}], "wise": [], "vsx": [{"ra": 1.0, "dec": 2.0, "name": "X"}]}


class KeepCatalogsTests(unittest.TestCase):
    def setUp(self):
        self.cache = tempfile.mkdtemp()
        self.patches = [
            mock.patch.object(step1_ingest, "CACHE", self.cache),
            mock.patch.object(step1_ingest, "download_spherex_cutouts",
                              return_value=(["a.fits", "b.fits"], [1, 2], 2, 2)),
            mock.patch.object(step1_ingest, "query_sia2", return_value=[]),
            mock.patch.object(step1_ingest, "describe_sources", return_value=[]),
            mock.patch.object(step1_ingest, "download_catalogs",
                              side_effect=AssertionError("must not query catalogues")),
        ]
        for p in self.patches:
            p.start()
        self.name = sorted(step1_ingest.TARGETS)[0]

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.cache, ignore_errors=True)

    def _meta(self):
        with open(os.path.join(self.cache, f"{self.name}_meta.json")) as f:
            return json.load(f)

    def test_existing_catalogues_and_snapshot_are_kept(self):
        with open(os.path.join(self.cache, f"{self.name}_meta.json"), "w") as f:
            json.dump({"target": self.name, "catalogs": CATS, "catalog_snapshot_id": "OLD-ID"}, f)
        step1_ingest.ingest_target(self.name, skip_catalogs=True)
        meta = self._meta()
        self.assertEqual(meta["catalogs"], CATS)
        self.assertEqual(meta["catalog_snapshot_id"], "OLD-ID")
        self.assertEqual(meta["paths"], ["a.fits", "b.fits"])          # images were refreshed

    def test_new_field_gets_empty_catalogues(self):
        with mock.patch.dict(os.environ, {"SPHEREX_CATALOG_PARQUET": "false"}):
            step1_ingest.ingest_target(self.name, skip_catalogs=True)
        self.assertEqual(self._meta()["catalogs"], {"gaia": [], "wise": [], "vsx": []})


if __name__ == "__main__":
    unittest.main()
