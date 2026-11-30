# v17a results (23 Nov 2026)

Same data and protocol as v16 (nested leave-patches-out, 6x3 folds, 5-seed judge). Threshold 0.5.

| model | real variables | sim asteroids | steady FA | glitch FA | ECE | ECE after Platt | asteroid exam | exam steady FA | exam ECE |
|---|---|---|---|---|---|---|---|---|---|
| v16 website (baseline) | 0.231 | 0.807 | 0.019 | 0.021 | 0.058 | - | 59/65 | 0/76 | 0.094 |
| v17a (M1+M2+A5+C2+E4+L3) | 0.231 | 0.856 | 0.024 | 0.026 | 0.054 | 0.026 | 59/65 | 0/76 | 0.098 |
| v17a without M2 | 0.246 | 0.808 | 0.019 | 0.034 | 0.056 | 0.029 | 59/65 | 0/76 | 0.095 |
| **v17a without A5 (chosen)** | **0.262** | **0.863** | 0.022 | 0.026 | **0.049** | **0.022** | 59/65 | 0/76 | **0.080** |
| v17a without M1 | 0.215 | 0.843 | 0.021 | 0.022 | 0.052 | 0.025 | 57/65 | 0/76 | 0.108 |

Reading (65 variables -> one star = 1.5 points, so variable differences are within noise):
- M2 (real-sky-likeness weights): +5 points on simulated asteroids, glitch FA 3.4% -> 2.6%. Keep.
- M1 (three experts): +2 asteroids on the real-sky exam, better calibration there. Keep.
- A5 (random PSF-failure blanking): slightly worse everywhere and does not shrink the sim/real gap (AUC 0.804 -> 0.808). Drop.
- M5 Platt calibration halves real-sky ECE (5% -> 2%), but a calibrator fitted on the variable exam makes the asteroid exam worse (ECE 0.17): calibrate per class.
- Variables stay at ~25%: same 65 labels as v16. The fix is Track 2's larger answer key (v17b).

Gap check: sim vs real AUC 0.804 (full feature set) -> 0.622 with M2 weights (in-sample weights, optimistic).

# v17b: trained on Track 2's honest answer key (realexam7)

Test = Track 2's realexam7: 35 changed_real, 115 negatives (77 steady + 38 catalogued-but-quiet). All leave-patches-out.

| model | changed caught | false alarms | note |
|---|---|---|---|
| v17a (trained on v16 labels), scored leave-patches-out | 14/35 = 40% | 2/115 = 1.7% | honest number; the 29/35 from the all-patch final model was memory |
| **v17b (trained on realexam7 labels)** | **21/35 = 60%** | 4/115 = 3.5% | better labels: +20 points |
| measurement rule on independent half B (no ML) | 22/35 = 63% | 0/115 | |fc_B| >= 7% and >= 2 sigma |
| **hybrid: v17b OR measurement** | **30/35 = 86%** (95% ~71-94%) | 4/115 = 3.5% | recommended |

v17b on v16's old exam: 24/65 variables, 36/581 steady flagged (6.2%) — consistent with Track 2's finding that v16's noise model over-labelled faint/crowded stars.
v17b asteroid exam (old): 59/65, 0/76 FA. Sim asteroids 88.3%, glitch FA 1.9%.

# v16 vs v17 comparison (all leave-patches-out)
Test A, new exam (35 changed / 115 not): v16-setup 15/35 FA 1/115 | v17a 14/35 FA 2/115 | v17b 21/35 FA 4/115 | measurement 22/35 FA 0 | v17b OR measurement 30/35 FA 4/115
Test B, old exam: v16 web 23.1% FA 1.9% | v16 rerun 26.2% FA 1.4% | v17a 26.2% FA 2.2% | v17b 36.9% FA 6.2%
Test C, sims: sim asteroids 80.7 / 80.1 / 86.3 / 88.3 %; glitch FA 2.1 / 2.3 / 2.6 / 1.9 %
Test D, old asteroid exam: all 59/65, 0/76
