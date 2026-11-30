# Model card: SPHEREx-Lens real/bogus model `rb-v19-2026.11.30` (default)

Generated 2026-11-30. Report: `docs/ml-report-v19.html`; history v1-v18: `docs/ml-report-v1-v18.html`.

## Intended use
Ranks detections in the difference of two epoch co-adds by how likely they are real astrophysical changes (variable stars, movers) rather than artefacts. It is a *ranking aid*: it never changes the rule-based KNOWN/CANDIDATE verdict, and a low score is not grounds to discard a detection without looking.

Each scored detection gets a **tier**: `candidate` (score >= 0.755, the cut chosen on training data for at most 0.3 fake detections per field), `review` (0.5-0.755, sent to the vote queue) or `low`.

## Model
Same family as v18: three LightGBM "experts" (all examples / movers / brightness changes) and a small "judge" averaged over 5 seeds, exported to plain NumPy arrays (the website needs no LightGBM). Inputs: v18's 61 numbers, 11 v19 numbers (wavelength mismatch at the detection, local noise, mover shape, bright-star halo) and 6 red/blue stack numbers (S in the all / blue D1-D3 / red D4-D6 stacks, which stack found it, red-blue contrast); 72 of the 78 are used (sky position, crowding and star colour are left out because they act as shortcuts). Serving code: `spherexlens/ml/v19.py` + `v18.py` + `imagefeat.py` + `spherexlens/stacks.py`; it reproduces the training scores exactly (`tests/test_ml_v19.py`; max difference 0.0 on 83,919 locked-test rows and through the website's own scoring path).

**Needs `DETECTION_STACKS = "all,blue,red"`** (the default since v19).

## Data (real sky only)
- **1,296 SPHEREx DR1 + QR3 fields + 42 earlier patches**, each run through the website's own path (wavelength-matched multi-detector co-adds, all / blue / red stacks). Fields chosen for long-period variables, RR Lyrae, eclipsing binaries, Cepheids, young stars, globular clusters, blazars and random sky.
- **Labels:** catalogued variables (VSX, Gaia DR3, ASAS-SN, OGLE) that changed by >= 10% at >= 3 sigma = changed; steady Gaia stars and quiet catalogued variables = not changed; 34,148 real training rows.
- **Independent check with ATLAS** forced photometry: 112 "changed" labels ATLAS contradicts and 9 "steady" labels it confirms as changed were dropped. ATLAS's "confirmed" rule (|z| >= 4, change >= 20%) was set on 300 steady check stars, where it is wrong 0.9% of the time.
- **False alarms:** 84,211 detections from split-visit null tests on real images (one visit split in two halves; anything found is an artefact).
- **No planted changes and no simulations.** Steady stars are re-weighted so that "bright saturated star" alone does not mean "changed".

## Validation
Locked test: 245 fields (20% of every kind), chosen before any training and never used for training, tuning or choosing the cut.

| on the locked test | v18 | **v19** |
|---|---|---|
| catalogued changes found (stars) | 116/160 (73%) | **122/160 (76%)** |
| same, at v18's false-flag level | 116/160 (73%) | **135/160 (84%)** |
| steady stars flagged | 404/5149 (7.8%) | **86/5149 (1.7%)** |
| fake detections per field (split-visit null test) | 4.87 | **0.36** |
| AUC | 0.863 | **0.910** |
| precision / recall / PR-AUC (per change: one star between two visits; 250 real, 7,083 steady) | 0.30 / 0.74 / 0.56 | **0.70 / 0.82 / 0.86** |
| steady comparisons wrongly flagged | 6.1% (434) | **1.2% (87)** |
| later data, trained on earlier data only (time split) | 467/635 | **543/635** (0.9 points below training on all times) |

v19 95% intervals (bootstrap over fields): precision 0.63-0.76, recall 0.75-0.87, PR-AUC 0.80-0.90, steady flagged 1.0-1.5%. On real stars the top score band (0.9-1.0) is 87% real.

### Easy, medium and hard tests (both models; precision / recall / PR-AUC / steady flagged, per change)

The 245 locked fields (unseen by both models) split by the change's signal strength (S/N) into three tests with a third of the real changes each.

| test | real / steady | v18 | v19 |
|---|---|---|---|
| easy: strong signals (S/N >= 128) | 84 / 266 | 61% / 90% / 0.81 / 18.4% | **91% / 98% / 0.99 / 3.0%** |
| medium: S/N 44-128 | 83 / 959 | 38% / 73% / 0.70 / 10.5% | **83% / 90% / 0.96 / 1.6%** |
| hard: faint signals (S/N < 44) | 83 / 5,858 | 14% / 57% / 0.22 / 4.9% | **43% / 58% / 0.57 / 1.1%** |
| all together: the whole locked test | 250 / 7,083 | 30% / 74% / 0.56 / 6.1% | **70% / 82% / 0.86 / 1.2%** |

Steady stars with strong signals are bright stars, which leave the strongest leftovers, so "steady flagged" is highest in the easy test. v18's own exam (97% / 92% / 0.99 on 623 rows) was built for v18 (its own inputs, stars it trained on), so it is not used to compare the two.

## Limitations
- Tested on archived SPHEREx data only, not yet on live data or by independent reviewers.
- Finds clear changes well; misses more of the subtle ones (changes on normal unsaturated stars, RR Lyrae, young stars) and finds few uncatalogued changes.
- Some kinds have few test stars (RR Lyrae 20, young stars 26, normal stars 35; no globular-cluster or blazar changes in the locked test).
- Scores rank; they are not calibrated probabilities once artefacts are included.
- Retrain when the detection pipeline, co-add method or stack setting changes.

## Future work (goals for v20)
Measured on the locked fields:
- catalogued changes found >= 90% at the strict setting (v19: 76%);
- changes on normal stars >= 60% (v19: 49%); medium-strength ones (S/N 10-50) >= 50% (v19: 2/12);
- RR Lyrae >= 75% (v19: 50%), young stars >= 60% (v19: 50%);
- uncatalogued changes >= 35% (v19: 16%), with at least 50 ATLAS-confirmed ones in the test;
- globular-cluster and blazar changes measurable (>= 10-30 test stars per group);
- calibrated scores (every score band within +-10%); fake detections <= 0.3 per field on the test (v19: 0.36).

Artefacts: `ml/models/real_bogus-rb-v19-2026.11.30.joblib` + `.json` (named by `ml/models/LATEST.json`). Training code: `spherex-ml/v19/train21` (`train22.py`, `export27.py`).

---

## Previous model: `rb-v18-2026.11.25` (v18)
Still available with `SPHEREX_ML_MODEL=v18`; its own card is `ml/models/real_bogus-rb-v18-2026.11.25.json`. 61 inputs, trained on 281 real changes of 77 catalogued stars (86% in the LMC) and 342 steady stars from 42 patches plus 84,354 simulated rows. Its leave-patches-out numbers (AUC 0.989, 259/281 caught) were measured on its own small exam; on v19's 245 locked fields it finds 73% of catalogued changes and flags 7.8% of steady stars.

## Previous model: `rb-2026.11.13-1` (v1)
Still available with `SPHEREX_ML_MODEL=v1`; its own card is `ml/models/real_bogus-rb-2026.11.13-1.json`.
HistGradientBoosting on 22 features with isotonic calibration, trained on 12,150 mostly synthetic labels (6,519 injected "real", 5,631 null-test and masked "bogus") from 18 fields. Held-out precision 0.957 and recall 0.930 were **inflated by dipoles**: injected movers were dipoles and almost no bogus examples were, so "is it a dipole" alone separated them (per kind: dipoles 1.0 / 1.0; brightening 0.895 / 0.817; fading 0.716 / 0.63). The "mask" bogus label was defined by a feature (`masked_frac`), and 6 of its 22 features were always empty.
