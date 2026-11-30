"""The downloader keeps the wavelength order it was given (audit P4, 2026-11-25)."""
import unittest
from unittest import mock

import step1_ingest


def cand(name, dl, s_ra):
    return {"obs_id": name, "energy_bandpassname": "SPHEREx-D1", "_dlnlam": dl, "s_ra": s_ra, "s_dec": 0.0}


class WavelengthOrderTests(unittest.TestCase):
    def run_slot(self, candidates, keep, bad=()):
        tried = []

        def dl(row, ra, dec, size_deg=0.2, overwrite=False):
            tried.append(row["obs_id"]); return row["obs_id"] + ".fits"

        def val(fname, ra, dec):
            return (fname[:-5] not in bad), "masked"

        with mock.patch.object(step1_ingest, "select_exposures", return_value=([(1, candidates)], 1)), \
                mock.patch.object(step1_ingest, "download_cutout", side_effect=dl), \
                mock.patch.object(step1_ingest, "validate_cutout", side_effect=val), \
                mock.patch.object(step1_ingest.time, "sleep", lambda s: None):
            paths, epochs, _, _ = step1_ingest.download_spherex_cutouts(0.0, 0.0, rows=[], keep_per_slot=keep)
        return [p[:-5] for p in paths], tried

    def test_matched_exposure_beats_one_closer_to_the_centre(self):
        c = [cand("centre_but_off", 0.05, 0.0), cand("matched", 0.002, 0.5), cand("mid", 0.03, 0.1)]
        kept, _ = self.run_slot(c, keep=1)
        self.assertEqual(kept, ["matched"])

    def test_second_exposure_must_be_within_the_limit(self):
        c = [cand("matched", 0.002, 0.5), cand("off1", 0.03, 0.0), cand("off2", 0.05, 0.1)]
        kept, tried = self.run_slot(c, keep=2)
        self.assertEqual(kept, ["matched"])
        self.assertNotIn("off2", tried)

    def test_two_matched_exposures_are_both_kept(self):
        c = [cand("m1", 0.002, 0.5), cand("m2", 0.008, 0.1), cand("off", 0.05, 0.0)]
        kept, _ = self.run_slot(c, keep=2)
        self.assertEqual(sorted(kept), ["m1", "m2"])

    def test_best_available_is_used_when_no_match_validates(self):
        c = [cand("matched", 0.002, 0.5), cand("far", 0.09, 0.0), cand("nearer", 0.03, 0.1)]
        kept, _ = self.run_slot(c, keep=1, bad=("matched",))
        self.assertEqual(kept, ["nearer"])             # closest wavelength among the rest

    def test_unmatched_slots_keep_the_old_centre_order(self):
        c = [{"obs_id": "far", "s_ra": 0.5, "s_dec": 0.0}, {"obs_id": "near", "s_ra": 0.01, "s_dec": 0.0}]
        kept, _ = self.run_slot(c, keep=1)
        self.assertEqual(kept, ["near"])


if __name__ == "__main__":
    unittest.main()
