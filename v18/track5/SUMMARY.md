# Track 5 (v18 data build): astexam8, glitch8, sim8_single

Fields: 2122 (845 from astexam7 re-emitted + 1277 new; 27 with 0 detections); partner-epoch JPL check done for 2122.
Frame pairs: 217 (49 Track 3 + 168 new); distinct sky groups (sibling detectors D1/D4, D2/D5, D3/D6 share sky): 118.

## Asteroids (y=1, src 20)

Total 1254 detections of 748 numbered objects. By origin: {'astexam7': 294, 'track5': 960}. Epoch: {'target': 1222, 'partner': 32}.

| detector | asteroids |
|---|---|
| D1 | 227 |
| D2 | 403 |
| D3 | 250 |
| D4 | 167 |
| D5 | 108 |
| D6 | 99 |

| predicted V | asteroids |
|---|---|
| 0-14 | 91 |
| 14-15 | 82 |
| 15-16 | 167 |
| 16-17 | 360 |
| 17-18 | 444 |
| 18-18.5 | 93 |
| 18.5-19 | 17 |

| blob sign (kind) | asteroids |
|---|---|
| dipole | 5 |
| +blob | 645 |
| -blob | 604 |
| other | 0 |

By detector and sign: {"D1": {"+": 114, "-": 112, "dipole": 1}, "D2": {"+": 210, "-": 191, "dipole": 2}, "D3": {"+": 122, "-": 127, "dipole": 1}, "D4": {"+": 84, "-": 82, "dipole": 1}, "D5": {"+": 67, "-": 41, "dipole": 0}, "D6": {"+": 48, "-": 51, "dipole": 0}}

Steady stars (src 26, y=0): 6993.  Uncertain asteroid matches (src 27, y=-1): 145.

Rows by src: {"20": 1254, "21": 266, "22": 75, "25": 23309, "26": 6993, "27": 145, "50": 3999}

## Partner-epoch check (L2)

Old fields (astexam7): {"previously_unlabelled_rows": 8176, "now_partner_epoch_asteroid_matches_by_src": {"20": 17, "27": 7}, "now_labelled_asteroid": 17}

All fields: {"asteroid_rows_from_partner_epoch": 32, "any_asteroid_match_partner_epoch": 66}

## Real glitch labels (L1, src 50, y=0)

astexam8: 3999 rows in 1364 fields / 208 frame pairs.
| glitch_type | rows |
|---|---|
| halo | 815 |
| overflow | 829 |
| bright_star_residual | 263 |
| sur_error | 1042 |
| persistence | 318 |
| nonfunc | 219 |
| bloom | 353 |
| streak | 122 |
| crosstalk | 27 |
| cold | 2 |
| snowball | 9 |

By rule: {"a": 3093, "b": 263, "ab": 643}; by kind: {"0": 766, "2": 1649, "1": 1584}; by detector: {"D1": 779, "D2": 1157, "D3": 897, "D4": 609, "D5": 322, "D6": 235}

Confidence (glitch_conf): {"low": 2099, "high": 1900}; high-confidence by type: {"overflow": 829, "bright_star_residual": 263, "halo": 17, "sur_error": 284, "bloom": 353, "streak": 122, "persistence": 14, "nonfunc": 7, "cold": 2, "snowball": 9}; high-confidence rows in 692 fields. 'low' = rule-(a) types whose rate equals the chance rate below (halo, sur_error, persistence, nonfunc, crosstalk): noisy labels.

Chance coincidence of rule (a) (random positions, 12160 cores; per-exposure base rates {'': 0.8847, 'halo': 0.0379, 'sur_error': 0.0376, 'persistence': 0.0187, 'nonfunc': 0.015, 'overflow': 0.0031, 'bloom': 0.0001, 'crosstalk': 0.0021, 'streak': 0.0008}). observed / expected-by-chance / implied purity among the 18096 eligible (no-star, no-asteroid) detections:

| type | [observed, chance, purity] |
|---|---|
| bloom | [353, 1.7, 1.0] |
| cold | [2, 0, 1.0] |
| crosstalk | [27, 43.6, 0.0] |
| halo | [815, 800.1, 0.02] |
| nonfunc | [219, 318.7, 0.0] |
| overflow | [829, 66.3, 0.92] |
| persistence | [318, 395.1, 0.0] |
| snowball | [9, 0, 1.0] |
| streak | [122, 17.5, 0.86] |
| sur_error | [1042, 793.2, 0.24] |

glitch8 (realexam7, co-add mode): 153 glitch rows of 2761 in 20 patches.
| glitch_type | rows |
|---|---|
| overflow | 105 |
| persistence | 11 |
| sur_error | 31 |
| crosstalk | 1 |
| bright_star_residual | 3 |
| bloom | 2 |

By rule: {"a": 126, "ab": 24, "b": 3}; by patch: {"Andromeda_M31": 5, "Barnards_Star": 2, "Betelgeuse": 28, "Bulge_North": 3, "Crab_M1": 5, "Ecl_150": 5, "Kepler_Field": 1, "Lagoon_M8": 13, "M4": 2, "Ophiuchus_Plane": 1, "Orion_M42": 4, "Pleiades_M45": 3, "Proxima_Cen": 3, "RW_Aurigae": 2, "R_Draconis": 24, "SMC_Wing": 5, "SgrA_star": 16, "Sirius": 29, "Sombrero_M104": 1, "WISE_0855": 1}

Total real glitch rows: 4152 from 1384 fields/patches; high-confidence: 2053 rows from 712 fields/patches.

## v17 asteroid head: 'no known source' flags by glitch type

- astexam8: {"rows": 36041, "no_known_source_rows": 18096, "flagged_no_known_source": 1062, "flagged_by_glitch_type": {"(not a labelled glitch)": 838, "bloom": 42, "bright_star_residual": 8, "crosstalk": 3, "halo": 33, "nonfunc": 15, "overflow": 49, "persistence": 10, "streak": 3, "sur_error": 61}, "glitch_rows_scored_ge_0.5": 224, "glitch_rows": 3999, "asteroids_scored_ge_0.5": 838, "asteroids": 1254}
- glitch8: {"rows": 2761, "no_known_source_rows": 748, "flagged_no_known_source": 51, "flagged_by_glitch_type": {"(not a labelled glitch)": 33, "bright_star_residual": 1, "overflow": 4, "sur_error": 13}, "glitch_rows_scored_ge_0.5": 18, "glitch_rows": 153, "asteroids_scored_ge_0.5": null, "asteroids": null}

## sim8_single (A3)

Rows by src: {"60": 511, "61": 287, "62": 260, "63": 175, "64": 488, "65": 403}; by class: {"asteroid(y=1)": 1259, "glitch(y=0)": 865}; injected: {"asteroid": 1259, "glitch": 865}
By detector: {"D1": 368, "D4": 357, "D5": 189, "D6": 285, "D2": 513, "D3": 412}; by variant: {"random_sky": 999, "source_residual": 78, "flag_edge": 117, "cosmic_ray": 92, "near_bright_star": 260, "misregistration": 162, "ghost_defocused": 13, "persistence_virtual": 356, "persistence_star": 47}

## Adversarial validation (sim8_single vs real astexam8, LightGBM, GroupKFold(5) by frame pair)

| comparison | n sim | n real | AUC | top shifted features (gain share, KS, median sim/real) |
|---|---|---|---|---|
| sim_vs_all_real | 2124 | 35254 | 0.9629 | d_psf_corr (0.259, 0.647, [0.87, 0.321]); bright_star_gmag (0.059, 0.094, [14.359, 14.319]); d_neg_frac (0.053, 0.567, [0.103, 0.443]); psf_chi2 (0.048, 0.541, [7.559, 233.835]) |
| sim_vs_labelled_real | 2124 | 11959 | 0.9425 | d_psf_corr (0.18, 0.625, [0.87, 0.376]); col1 (0.171, 0.466, [3.297, 1.959]); masked_frac (0.108, 0.231, [0.0, 0.061]); col2 (0.092, 0.217, [2.922, 2.656]) |
| sim_ast_vs_real_ast | 1259 | 1191 | 0.6408 | bright_star_gmag (0.072, 0.184, [14.383, 14.842]); bright_star_dist_arcsec (0.057, 0.155, [58.216, 73.19]); pair_sep_arcsec (0.048, 0.118, [93.579, 107.31]); noise_ratio (0.039, 0.122, [1.014, 1.009]) |
| sim_glitch_vs_real_glitch | 865 | 3908 | 0.9625 | masked_frac (0.244, 0.558, [0.0, 0.286]); d_psf_corr (0.144, 0.507, [0.82, 0.364]); bright_star_gmag (0.058, 0.333, [14.284, 12.123]); psf_chi2 (0.03, 0.431, [13.56, 398.804]) |
| sim_glitch_vs_real_glitch_rule_b_only | 865 | 264 | 0.9904 | bright_star_gmag (0.574, 0.859, [14.284, 9.376]); noise_ratio (0.147, 0.752, [1.023, 1.358]); bright_star_dist_arcsec (0.079, 0.675, [59.042, 16.734]); masked_frac (0.019, 0.388, [0.0, 0.204]) |
| sim_vs_real_same_classes | 2124 | 5099 | 0.8772 | masked_frac (0.221, 0.475, [0.0, 0.224]); d_psf_corr (0.086, 0.453, [0.87, 0.522]); bright_star_gmag (0.056, 0.238, [14.359, 13.294]); psf_chi2 (0.044, 0.403, [7.559, 164.986]) |


## How it was built (code in track5/code)

- t5.py common setup; Track 3 code imported read-only (t3common, sbq, plan3, build3); all outputs in track5.
- plan5.py new frame pairs: (1) the sibling detector of every Track 3 pair (D1<->D4, D2<->D5, D3<->D6 image the same sky at
  the same moment, so Track 3's whole-frame JPL lists apply unchanged) and Track 3 pairs planned but never given fields;
  (2) new-sky pairs at 35 more ecliptic points (|b| > 15 deg): a short-detector pair plus its long-wavelength sibling.
- select5.py fields: numbered asteroids inside the target frame, brightest first with jitter; short detectors V <= 18.3,
  D4 V <= 17.8, D5/D6 V <= 17.0 (astexam7 single-exposure recovery: D5 4/49, D6 0/8 at V 17-18, ~100% at V < 17).
  Partner = same detector, other survey epoch, |d ln lambda| <= 0.012 (website rule; Track 3 allowed 0.025), chosen
  greedily so fields share partner exposures.  Same 95x95 IRSA cut-outs and catalogues as Track 3 (AllWISE per field;
  Gaia DR3 from IRSA's copy while the ESA archive was down).
- build5.py = Track 3's build3.build unchanged (rebuilt fields bit-identical), output folders redirected; pair_feats (E3)
  come from it for every field.
- 18 astexam7 files were stale (first, non-wavelength-matched design, not built from their specs2): rebuilt from specs2
  (raw8_t3fix/) and re-emitted from those (rebuilt_t3fix = True).
- partner_jpl2.py (L2): JPL sb_ident two-pass at the partner exposure time; partner exposures clustered (<= 16 h, <= 3 deg),
  objects moved linearly with JPL rates to each exact partner time (validated vs exact queries: p99 0.1" for |dt| < 6 h,
  p99 2.8" for 6-24 h; match radius 12.3").  Objects faster than ~65"/h can leave the 0.15 deg box margin.
- label5.py: precedence asteroid > steady > glitch > unknown; Track 3 asteroid/steady rules at BOTH epochs; glitch rule as
  specified (core r <= 2 native px of the flux exposure: +blob -> later epoch, -blob -> earlier, dipole -> both).
  FLAGS planes read from the MSKN* keywords of a full level-2 FLAGS header (the cut-out service strips them): 0 TRANSIENT,
  1 OVERFLOW, 2 SUR_ERROR, 6 NONFUNC, 7 DICHROIC, 9 MISSING_DATA, 10 HOT, 11 COLD, 12 FULLSAMPLE, 14 PHANMISS, 15 NONLINEAR,
  17 PERSIST, 19 OUTLIER, 20 CROSSTALK, 21 SOURCE, 22 GHOST, 23 GHOST_FPA, 24 GHOST_EXT, 25 STREAK, 26 BLOOM, 27 SNOWBALL,
  28 HALO (no PHANTOM/REFERENCE planes in l2b-v27).  Artefact planes used: 0,1,2,4,6,9,10,11,14,17,20,22-28.
  lbl_core_flag_bits / lbl_core1_flag_bits are label provenance only - never use them (or any FLAGS number) as features.
  No flag-derived feature columns were added to X/CF/COL.
- glitch_real7.py (realexam7, co-add mode): same rule, but (a) needs artefact planes in a MAJORITY of the exposures co-added
  into the flux visit (one flagged exposure of 10-40 is chance and is masked by the co-add anyway); asteroids checked with
  one JPL query per visit moved linearly to every exposure time of the visit.
- sim5.py (A3), adv5.py (adversarial check), score5.py (v17 scores), summarize5.py, write_summary5.py.

## sim8_single src codes

| src | generator | class | injection |
|---|---|---|---|
| 60 | G1 random sky | asteroid y=1 | real-star PSF template from the same exposure (own sub-pixel phase), trailed 5-80"/h, one epoch |
| 61 | G1 random sky | glitch y=0 | source_residual (shift/blur mismatch on a non-Gaia WISE source) / flag_edge (blob 0.5-2 px from artefact-flagged pixels) / cosmic_ray (1-3 px + IPC) |
| 62 | G2 near bright star | asteroid y=1 | as 60, 9-30" from a Gaia G <= 12.5 star |
| 63 | G2 near bright star | glitch y=0 | misregistration (wing residual a*(shift(star,0.3-1 px)-star) outside r 1.3 px) / ghost_defocused (template blurred sigma 0.7-1.5 px at 9-30") |
| 64 | G3 persistence | asteroid y=1 | as 60 |
| 65 | G3 persistence | glitch y=0 | template (diffusion-blurred) at bright star + previous-exposure pointing step (11.8' in a 4-exposure sequence), 1e-4..1e-2 of the star; virtual star otherwise |

One object of each class per run per real frame pair (3+3 per field polluted the field-context CF numbers, AUC 0.98);
same V-equivalent distribution for both classes, p(V) ~ 10^(0.35 V) on 14-18.5, per-detector flux calibration from
solar-analog Gaia stars x the measured real-asteroid/solar ratio (cache/calib5.json).

## Keys added

astexam8: mode, detector (per row), glitch_type, glitch_rule, ast_side, flux_epoch, sky_group, field_origin, rebuilt_t3fix,
partner_asteroids_checked, lbl_core_flag_bits, lbl_core1_flag_bits.  glitch8: + mode="coadd", detector=0, lbl_flag_frac,
lbl_n_exposures, ast_near, asteroids_checked.  sim8_single: + sim_gen, sim_variant, inj_epoch, inj_flux, host_field,
n_injected (vmag = injected V-equivalent, inj_snr = expected aperture S/N).
