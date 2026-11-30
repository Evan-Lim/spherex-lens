# v18 variable head (23 Nov 2026) — trained on Track 4 realexam8, star-weighted, no M2/A5, leave-patches-out
Exam: 281 changed rows (77 stars, 14 patches), 342 not-changed (steady + catalogued-quiet).
| | v17b | v18 |
|---|---|---|
| AUC | 0.881 | 0.989 |
| ML @0.5 caught | 207/281 (40/77 stars) | 259/281 (62/77 stars) |
| ML @0.5 FA | 6/342 | 8/342 |
| ML OR measurement caught | 233/281 (56/77 stars) | 270/281 (71/77 stars) |
| ML OR measurement FA | 7/342 | 9/342 |
| ML AND measurement | - | 130/281, 0/342 FA |
Fairness: AUC within G bins 0.91-0.995; within LMC 0.985; |fc_B| alone 0.987. Quiet-vs-steady 0.616 (want 0.5).
Gaps: only 12 negatives at G 15.5-17 (faint FA untested); pulsator 6, eclipsing 11 rows.
