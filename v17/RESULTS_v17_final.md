# SPHEREx-Lens v17 — final (23 Nov 2026)

v17 = two heads (report M1 done properly), no M2, no A5. Trained on the laptop (LightGBM, CPU).
- Asteroid/glitch head: models/v17a_noM2_final.joblib (3 experts, v16 labels). Threshold is a policy choice (below).
- Variable head: models/v17b_noM2.joblib (3 experts, Track 2 realexam7 labels) OR wavelength-matched measurement on the
  independent half of exposures (|fc_B| >= 7% and >= 2 sigma). Needs Track 2's matched photometry in the pipeline.

## Variables — Track 2 honest exam (35 changed / 115 not), leave-patches-out
| model | AUC | caught @0.5 | false alarms @0.5 |
|---|---|---|---|
| v16 setup (old labels) | 0.686 | 15/35 | 1/115 |
| v17 variable head (ML only) | 0.922 | 21/35 | 3/115 |
| v17 variable head OR measurement | - | 30/35 (86%, 95% ~71-94%) | 3/115 (2.6%) |

## Asteroids — Track 3 exam (276 asteroids, 2,137 steady, 845 new ecliptic fields, never trained on)
| model | AUC | @0.5 caught / steady FA | caught at 1% steady FA (threshold cross-fitted by frame pair) |
|---|---|---|---|
| v16 setup | 0.987 | 47.1% / 0.05% | 80.1% (threshold fit on exam) |
| v17 asteroid head | 0.989 | 54.7% / 0.09% | 80.8% (223/276), FA 1.03% |
| (rejected) v17a with M2 | 0.970 | 64.9% / 1.5% | 53.3% |
| (rejected) v17b with M2 | 0.949 | 64.1% / 2.3% | 49.3% |
By brightness (v17a w/ M2 @0.5 shown in astexam7_scores.json): faint V18-19 is the hard part. Max reachable ~V18.5 in single exposures.

## Operating point trade-off (asteroid head, simulated glitches)
| threshold | asteroids caught (new exam) | steady FA | simulated glitches let through |
|---|---|---|---|
| 0.50 | 54.7% | 0.09% | 3.2% |
| 0.17 | ~81% | 1.0% | 11.0% |
v16 has the same trade-off (0.15 -> 11.3% glitches). Pick per use: alert list (0.5) vs completeness (0.17 + human vote).

## Lessons
- Variables: the gain is from better LABELS (AUC 0.69 -> 0.92), not from algorithm changes.
- M2 (real-sky weighting) hurt asteroids badly (its real-sky pool had no asteroids). Dropped.
- A5 hurt slightly. Dropped. M1 neutral-to-positive. Kept.
- The old exams were too small/easy: every model scored 59/65 on the old asteroid exam.
