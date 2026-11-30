"""
Download extra EVALUATION fields centred on fast-moving stars (audit P7).

    python scripts/ingest_eval_movers.py [--cache data_cache_eval] [--keep-per-slot 2]
    python -m spherexlens.eval.run --cache data_cache_eval --out eval/movers

The 18 website fields hold almost no real mover the pipeline can measure (Barnard's Star
saturates SPHEREx; most other fast stars move < 2" between visits), so the answer key had
no real mover at all.  These fields are not website fields: they exist only to test whether
real fast stars come out as movers.  Chosen from Gaia DR3 (pm > 4"/yr, G < 16, queried at
IRSA 2026-11-25) as stars faint enough not to saturate SPHEREx that move >= 2" between
their SPHEREx DR1 visits.  Positions/motions are Gaia DR3 (epoch 2016.0).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

EVAL_MOVERS = {
    # name: Gaia DR3 source_id, ra, dec (2016.0), pm_ra*, pm_dec (mas/yr), G
    "Wolf_359":     ("3864972938605115520", 164.10319030756, 7.00272694098, -3866.338, -2699.215, 11.04),
    "Teegarden":    ("35227046884571776", 43.26964247679, 16.86437381898, 3429.083, -3805.541, 12.26),
    "Gaia_7789476": ("778947608243864320", 166.35208967877, 43.52590762036, -4339.850, 960.696, 12.26),
    "Gaia_3098328": ("3098328182579892096", 122.99468256110, 8.75040152206, 1069.812, -5094.220, 11.40),
    "Eri40_C":      ("3195919254111314816", 63.82965602087, -7.67090338261, -2247.183, -3409.824, 9.78),
    "Kapteyn":      ("4810594479418041856", 77.95993735022, -45.04381269936, 6491.223, -5708.614, 8.06),
}


def targets():
    return {name: {"ra": ra, "dec": dec, "pm_ra": pmra, "pm_dec": pmdec, "pos_epoch": 2016.0,
                   "type": "Mover_eval", "common": f"{name.replace('_', ' ')} (Gaia DR3 {sid}, G {g})"}
            for name, (sid, ra, dec, pmra, pmdec, g) in EVAL_MOVERS.items()}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="data_cache_eval")
    ap.add_argument("--keep-per-slot", type=int, default=2)
    ap.add_argument("--targets", nargs="*")
    a = ap.parse_args(argv)
    os.environ["SPHEREX_CACHE"] = a.cache              # catalogue snapshots land beside the images
    import step1_ingest
    os.makedirs(a.cache, exist_ok=True)
    step1_ingest.CACHE = a.cache                       # never write into the website's data_cache
    step1_ingest.TARGETS.update(targets())
    for name in a.targets or list(EVAL_MOVERS):
        rec = step1_ingest.ingest_target(name, keep_per_slot=a.keep_per_slot)
        if rec is None:
            print(f"  {name}: nothing downloaded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
