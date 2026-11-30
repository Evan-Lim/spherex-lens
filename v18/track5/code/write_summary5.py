"""track5/summary.json -> track5/SUMMARY.md (numbers only; prose sections are in SUMMARY_notes.md and appended)."""
import json
import os

import t5


NOTES = """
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
"""

S = json.load(open(os.path.join(t5.HERE, "summary.json")))
L = []
a = L.append


def tbl(d, h1, h2):
    a(f"| {h1} | {h2} |"); a("|---|---|")
    for k, v in d.items():
        a(f"| {k} | {v} |")
    a("")


a("# Track 5 (v18 data build): astexam8, glitch8, sim8_single\n")
f = S["fields"]; fp = S["frame_pairs"]
a(f"Fields: {f['total']} ({f['astexam7_origin']} from astexam7 re-emitted + {f['new']} new; {f['empty']} with 0 detections); "
  f"partner-epoch JPL check done for {f['partner_checked']}.")
a(f"Frame pairs: {fp['total']} ({fp['astexam7']} Track 3 + {fp['new']} new); distinct sky groups (sibling detectors D1/D4, D2/D5, D3/D6 share sky): {fp['sky_groups']}.\n")
a("## Asteroids (y=1, src 20)\n")
A = S["asteroids"]
a(f"Total {A['total']} detections of {A['unique_objects']} numbered objects. By origin: {A['by_origin']}. Epoch: {A['by_epoch_side']}.\n")
tbl(A["by_detector"], "detector", "asteroids")
tbl(A["by_V"], "predicted V", "asteroids")
tbl(A["by_sign"], "blob sign (kind)", "asteroids")
a("By detector and sign: " + json.dumps(A["by_detector_sign"]) + "\n")
a(f"Steady stars (src 26, y=0): {S['steady']}.  Uncertain asteroid matches (src 27, y=-1): {S['uncertain_asteroid_rows']}.\n")
a("Rows by src: " + json.dumps(S["rows_by_src"]) + "\n")
a("## Partner-epoch check (L2)\n")
a("Old fields (astexam7): " + json.dumps(S["partner_epoch_old_fields"]) + "\n")
a("All fields: " + json.dumps(S["partner_epoch_all"]) + "\n")
a("## Real glitch labels (L1, src 50, y=0)\n")
g = S["glitch_astexam8"]
a(f"astexam8: {g['rows']} rows in {g['fields']} fields / {g['frame_pairs']} frame pairs.")
tbl(g["by_type"], "glitch_type", "rows")
a("By rule: " + json.dumps(g["by_rule"]) + "; by kind: " + json.dumps(g["by_kind"]) + "; by detector: " + json.dumps(g["by_detector"]) + "\n")
a("Confidence (glitch_conf): " + json.dumps(g.get("by_conf")) + "; high-confidence by type: " + json.dumps(g.get("high_conf_by_type")) + f"; high-confidence rows in {g.get('high_conf_fields')} fields. 'low' = rule-(a) types whose rate equals the chance rate below (halo, sur_error, persistence, nonfunc, crosstalk): noisy labels.\n")
c = S["glitch_rule_a_chance"]
a(f"Chance coincidence of rule (a) (random positions, {c['random_positions']} cores; per-exposure base rates {c['base_rate_per_exposure']}). "
  "observed / expected-by-chance / implied purity among the "
  f"{c['eligible_rows']} eligible (no-star, no-asteroid) detections:\n")
tbl({k: v for k, v in c["observed_vs_chance"].items()}, "type", "[observed, chance, purity]")
if "glitch_realexam7" in S:
    r = S["glitch_realexam7"]
    a(f"glitch8 (realexam7, co-add mode): {r['glitch_rows']} glitch rows of {r['rows']} in {r['patches_with_glitch']} patches.")
    tbl(r["by_type"], "glitch_type", "rows")
    a("By rule: " + json.dumps(r["by_rule"]) + "; by patch: " + json.dumps(r["by_patch"]) + "\n")
    a(f"Total real glitch rows: {S['glitch_total']['rows']} from {S['glitch_total']['fields_or_patches']} fields/patches; high-confidence: {S['glitch_total']['high_conf_rows']} rows from {S['glitch_total']['high_conf_fields_or_patches']} fields/patches.\n")
if "score5" in S:
    a("## v17 asteroid head: 'no known source' flags by glitch type\n")
    for k, v in S["score5"].items():
        a(f"- {k}: " + json.dumps(v))
    a("")
a("## sim8_single (A3)\n")
s = S["sim8_single"]
a("Rows by src: " + json.dumps(s["rows_by_src"]) + "; by class: " + json.dumps(s["rows_by_class"]) + "; injected: " + json.dumps(s["injected_by_class"]))
a("By detector: " + json.dumps(s["rows_by_detector"]) + "; by variant: " + json.dumps(s["rows_by_variant"]) + "\n")
if "adv5" in S:
    a("## Adversarial validation (sim8_single vs real astexam8, LightGBM, GroupKFold(5) by frame pair)\n")
    a("| comparison | n sim | n real | AUC | top shifted features (gain share, KS, median sim/real) |"); a("|---|---|---|---|---|")
    for k, v in S["adv5"].items():
        tf = "; ".join(f"{t['name']} ({t['gain_share']}, {t['ks']}, {t['median_sim_real']})" for t in v["top_features"][:4])
        a(f"| {k} | {v['n_sim']} | {v['n_real']} | {v['auc']} | {tf} |")
    a("")
a(NOTES)
extra = os.path.join(t5.LOGS, "summary_extra.md")
if os.path.exists(extra):
    a(open(extra, encoding="utf8").read())
open(os.path.join(t5.HERE, "SUMMARY.md"), "w", encoding="utf8").write("\n".join(L))
print("\n".join(L)[:3000])
