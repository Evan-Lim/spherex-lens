# v19 (25 Nov 2026): time-split training and checks. Every number is from a LATER period than the training data.

## Variable / co-add model (the website model)
Train: 222 real rows from DR1-only visit pairs + simulations. Test: 401 rows from pairs involving QR3 (168 changed rows, 54 stars).
| | v18 recipe (3 experts + judge) | v19 simple (1 model) |
|---|---|---|
| AUC | 0.9945 | 0.9901 |
| changed caught @0.5 | 159/168 (95%, 90-97%) | 159/168 |
| stars caught | 45/54 | 45/54 |
| brand-new stars (never seen in training) | 20/26 stars, 26/32 rows | same |
| stars seen before (new epoch) | 133/136 rows | same |
| false alarms @0.5 | 4/233 | 6/233 |
| threshold from training period (2% FA) | 0.72 -> 158/168, 3/233 | 0.75 -> 158/168, 3/233 |
| calibration error | 2.1% | 2.7% |
| quiet-variable vs steady AUC (want 0.5) | 0.544 | 0.353 |
| review band (between tiers) | 2 rows | 3 rows |
Decision: keep the v18 recipe (M5 simplification rejected: more false alarms, worse shortcut check).

## Asteroid model (single-exposure research head)
Train: 1,218 earlier fields (684 asteroids). Test: 877 later fields (570 asteroids). AUC 0.9966.
| thresholds set on training period | asteroids caught | unexplained / field | asteroid share | real glitches passed | steady flagged |
|---|---|---|---|---|---|
| global (as v18) | 537/570 (94%, 92-96%) | 0.377 | 61% | 17/964 | 0/3,730 |
| per detector (M3) | 532/570 (93%) | 0.307 | 64% | 29/964 | 0/3,730 |
D4 unexplained flags in the later period: 1.29/field with one global threshold (others 0.08-0.60), confirmed.
Review tier by purity (M2): no band below the public threshold reaches 10% asteroids -> no asteroid review tier.

## Gates still open
Zooniverse labels (needs the user's account), MPChecker check of unexplained flags, Gaia DR4 (2 Dec),
training rows from the re-ingested website pipeline (download in progress).
