# SPHEREx-Lens v18 (25 Nov 2026) — trained on the laptop (LightGBM CPU); nothing deployed or pushed
Data built for v18: Track 4 realexam8 (281 changes / 77 stars, QR3 visits), Track 5 astexam8 (1,254 real asteroids,
6,993 steady, 1,900 high-confidence real glitches, 2,095 fields, 117 sky groups), sim8_single (2,124 single-exposure sims),
Track 6 OGLE phases + type map (Rubin: no overlap yet; Kaggle: login-only, nothing used).

## Asteroid head (models_v18_ast.joblib; NumPy trees included) — out-of-fold by sky group, at EQUAL unexplained flags/field
| unexplained flags/field | v17 asteroids | v18 asteroids | v17 faint V>=17.5 | v18 faint | real glitches passed v17 -> v18 |
| 0.25 (public) | 58.4% | 96.4% | 80/327 | 309/327 | 70 -> 36 |
| 0.47 | 66.5% | 97.5% | 119/327 | 315/327 | 132 -> 63 |
| 1.7 (review floor) | 84.3% | 98.8% | 212/327 | 319/327 | 559 -> 399 |
Lesson: without the partner-checked unlabelled rows as negatives, v18 learned "no star & no flags = asteroid"
(6.8 unexplained flags/field). Thresholds must be set on unexplained flags, not steady stars (steady is too easy).

## Variable head (v17/models/v18_var.joblib) — leave-patches-out on realexam8
| | v17 | v18 |
| AUC | 0.881 | 0.989 |
| ML OR measurement, stars caught | 56/77 | 71/77 |
| false alarms | 7/342 | 9/342 |
| real co-add glitches passed (153) | 16 | 25 -> 0 with the "on a known star" rule |
Final rule: detection on a catalogued star AND (ML >= 0.5 OR |fc_B| >= 7% at >= 2 sigma).

## Open issues
- Asteroid share of flags at the public tier is ~0.68: a third of public flags are unexplained (some may be unnumbered asteroids).
- Simulated glitches still unlike real ones (AUC 0.96); half of glitch types are chance-level labels (excluded).
- Variable positives: 86% LMC; pulsator 6, eclipsing 11; faint non-changing stars barely tested (12).
- Uncatalogued variable changes (discovery) are outside the variable rule by design.
- Gaia DR4 (planned 2 Dec 2026) not yet used. Not integrated into the website.
