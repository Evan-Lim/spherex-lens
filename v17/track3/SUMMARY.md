# astexam7: real-sky asteroid exam for v17b (Track 3)

Built 830 fields from 49 SPHEREx frame pairs on the ecliptic (16 ecliptic longitudes). 10619 detections: **276 real asteroids**, **2137 steady stars**, 8206 unlabelled.

## Counts vs targets

| item | target | got |
|---|---|---|
| real asteroid detections | >= 250 | 276 |
| ... at V 19-20.5 | >= 50 | 0 |
| steady stars | >= 1,000 | 2137 |
| ecliptic coverage | yes | all fields; median abs(ecl. lat) 0.79 deg, 95% 1.58 deg |

## Asteroids

- By predicted V: {'<17': 91, '17-19': 185, '19-20.5': 0}
- Kinds (0 dipole, 1 +blob, 2 -blob): {'0': 0, '1': 130, '2': 146, '3': 0}
- S/N p5/50/95: [6.3, 10.8, 141.6]; median S/N by V: {'<17': 27.700000762939453, '17-19': 8.600000381469727, '19-20.5': None}
- Motion rate p5/50/95 ("/h): [5.1, 31.2, 62.7]
- Recovery of each field's target asteroid by predicted V (single-exposure depth):

| target V | fields | detected | rate |
|---|---|---|---|
| <17 | 101 | 88 | 87% |
| 17-18 | 190 | 107 | 56% |
| 18-18.3 | 152 | 51 | 34% |
| 18.3-18.9 | 309 | 19 | 6% |
| 18.9-20.5 | 93 | 0 | 0% |

## Field mix

- Detectors: {'SPHEREx-D1': 147, 'SPHEREx-D2': 354, 'SPHEREx-D3': 79, 'SPHEREx-D4': 13, 'SPHEREx-D5': 174, 'SPHEREx-D6': 78}
- Ecliptic longitudes: {0: 50, 10: 36, 20: 75, 30: 39, 40: 72, 50: 29, 150: 93, 160: 9, 170: 72, 180: 33, 190: 81, 200: 32, 210: 49, 220: 29, 330: 69, 350: 77}
- Asteroid epoch side (A = earlier pair frame, B = later): {'B': 440, 'A': 405}
- Wavelength match target vs partner exposure, |d ln lambda| p50/p95/max: [0.0034, 0.0111, 0.0239] (website rule 0.012; fields up to 0.025 kept and flagged in `dlnlam`)

## Parity with the v16 asteroid exam (realexam_ast_no19_k)

- Code parity: rebuilding v16 field AST_1003 from its surviving cut-outs gives the same 15 detections and matching ensemble features (ens_n 19 = 19, ens_r2flux_med 0.065 vs 0.067); exact per-row parity is impossible because the v16 field centre was not saved (S/N within ~10%).
- Distribution KS distance, all rows (largest 8): [('X.abs_ecl_lat_deg', 0.418), ('CF.ens_alpha_sd', 0.183), ('CF.ens_n', 0.135), ('COL.col_expected', 0.099), ('CF.ens_alpha_med', 0.098), ('X.snr', 0.097), ('CF.ens_r2flux_med', 0.096), ('COL.col_slope', 0.096)]
- Distribution KS distance, asteroid rows (largest 8): [('X.snr', 0.747), ('X.psf_chi2', 0.707), ('CF.r2flux_rel', 0.635), ('X.fwhm_ratio', 0.484), ('X.abs_ecl_lat_deg', 0.433), ('X.ellipticity', 0.344), ('COL.z_col', 0.292), ('COL.frac_raw', 0.289)]
- Differences come from the data: astexam7 includes fainter asteroids (lower S/N), more detectors and more sky; v16's 65 asteroids were bright (S/N p5 25).

## Outages / service problems hit

- Retries logged: {('irsa.ipac.caltech.edu', 'HTTP 503'): 157, ('vizier.cds.unistra.fr', 'ConnectTimeout'): 20, ('irsa.ipac.caltech.edu', 'ChunkedEncodingError'): 26, ('irsa.ipac.caltech.edu', 'ConnectionError'): 106, ('irsa.ipac.caltech.edu', 'SSLError'): 6}
- AWS S3 copy (nasa-irsa-spherex) gave ~110 KB/s per connection from here, so full-frame downloads were abandoned for IRSA's cut-out service.


## Asteroid V distribution (labelled rows)

| predicted V | asteroid rows |
|---|---|
| 0-16 | 37 |
| 16-17 | 54 |
| 17-17.5 | 42 |
| 17.5-18 | 68 |
| 18-18.5 | 62 |
| 18.5-19 | 13 |
| 19-20.6 | 0 |

Asteroid rows by detector: {'D1': 37, 'D2': 178, 'D3': 24, 'D4': 5, 'D5': 20, 'D6': 12}.

## Why the V 19-20.5 target (>= 50) is not reachable

- Forced significance at the JPL-predicted positions of V 19-20.5 asteroids in single D1 exposures: 0.2-2.4 sigma (15 objects, cache/diag_*.json); the pipeline threshold is 6 sigma.
- Target recovery by predicted V over 845 fields: <17 87%, 17-18 56%, 18-18.3 34%, 18.3-18.9 6%, >=18.9 0 of 93.
- Recovery also depends on detector: at V < 18.3, D2 75%, D3 67%, D1 64%, D5 18% (asteroids are reflected sunlight, faint at 2.4-5 um).
- So a single SPHEREx exposure reaches about V 18.5 for asteroids. The website pipeline compares one exposure per epoch per detector for movers, so V 19-20.5 asteroids cannot appear as detections there either. Reaching them would need stacking along the predicted motion (shift-and-add), which the pipeline does not do.
- The 5 "V 19-20.5" matches found were S/N 7-35 detections (one a dipole) where the predicted object is below the noise; they are labelled `asteroid_uncertain` (src 27, y = -1) by an explicit rule (predicted V > 19.0), not as positives.

## Label rules (astexam7)

- asteroid (src 20, y=1): detection within 12.3" (2 SPHEREx px) of a numbered asteroid's JPL sb_ident two-pass geocentric position at the target exposure's mid-time, predicted V <= 19.0, and no Gaia source G <= 19.5 within 6".
- asteroid_uncertain (27, y=-1): match on top of a star, unnumbered object, or predicted V > 19.0. asteroid_toofaint (28, y=-1): V > 20.5.
- steady_star (26, y=0): Gaia G < 17 within 4", phot_variable_flag != VARIABLE, no VSX within 10", no asteroid within 30" at the target epoch, COL dominance >= 0.5, and Gaia DR3 photometric constancy A = sqrt(n_obs)/(flux/err) below 1.5x the median A of stars within 0.25 mag (value stored in `extra`).
- gaia_var / vsx (21/22, y=-1): catalogued variables, NOT measured here (kept unlabelled).
- unknown (25, y=-1): everything else.
- Partner exposure (the non-asteroid epoch) is the same detector from another survey epoch with the closest wavelength at the field centre (lvf.py), |d ln lambda| <= 0.025 (p95 0.011). Asteroids at the partner epoch were NOT checked (`partner_asteroids_checked` = False): such detections stay unlabelled; contamination of steady labels is estimated < 0.1%.

## Grouping for CV

Use `group` (frame pair id) or the ecliptic longitude in the field name (A7_L<lambda>_...) as the group: fields in one frame pair share exposures, and pairs at one longitude share sky.

## Files

- track3/astexam7/<field>.npz: v16 keys (X, stamps, y, kind, src, inj_snr, extra, CF, COL) + ra, dec, vmag, rate_arcsec_per_hr, ast_epoch, ast_sep_arcsec, designation, pair_feats (+ pair_feat_names: pair_sep_arcsec, pair_snr_ratio, pair_n_opposite_60; image-only, no JPL), group, band, epoch_mjd, n_ast_in_field, dlnlam, side, lam_um, partner_asteroids_checked.
- track3/specs2/*.json: full per-field inputs (cut-out paths, catalogues, JPL lists). track3/cutouts/: the stripped cut-outs. track3/plan/: frame pairs and JPL frame lists. track3/summary.json: all numbers incl. full KS tables.
- track3/astexam7_unmatched_v1/: 26 superseded fields from the first, non-wavelength-matched design (do not use).
- Code: t3common.py, plan3.py, plan_more.py, plan_more2.py, sbq.py, select3.py, build3.py, summarize3.py, make_summary.py, parity.py, diag3.py.

## Unresolved

- V 19-20.5 target: physically out of reach with single exposures (above).
- Asteroids at the partner epoch are unlabelled (JPL small-field queries cost 25-50 s each).
- 15 field files have 0 detections; 1 spec skipped (cut-out centres disagreed by 20").
- Exact per-row parity with realexam_ast_no19_k is impossible (v16 field centres not saved); code parity verified on AST_1003.
- Asteroid rows are concentrated in D2 (178/276) because short-wavelength detectors see asteroids best.
