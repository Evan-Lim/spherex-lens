"""
config.py
Central settings for the pipeline.  Every tunable number lives here, so it can
be changed in one place and so version.config_hash() changes whenever a result
could change.

Older modules (catalog_tools, step4_triage, step7_neowise) still keep their own
documented heuristic constants at the top of each file; new code reads from
here.  Values can be overridden with an environment variable of the same name
prefixed SPHEREX_ (e.g. SPHEREX_DETECTION_SIGMA=4.5).
"""
import os


def _env(name, default, cast=float):
    raw = os.environ.get("SPHEREX_" + name)
    if raw is None or raw == "":
        return default
    try:
        return cast(raw)
    except ValueError:
        return default


# ---- grid / detector -------------------------------------------------------
PIXSCALE_ARCSEC = 3.0               # common tangent-plane grid
NATIVE_PIXEL_ARCSEC = 6.2           # SPHEREx native pixel
NPIX = 180                          # 9' field on the 3" grid
PSF_SIGMA_PX_FALLBACK = 1.4         # Gaussian used only when a file has no PSF

# ---- detection -------------------------------------------------------------
# Default significance cut.  Phase 4 (eval) replaces this with a cut chosen
# from the measured null-test false-alarm rate; see eval/threshold.json.
# 6.0: chosen on the null test (decision A, 2026-11-13, 7 DR1 fields, robust
# S, physical dipole pairing, wider bright-star masks): fake CANDIDATEs per
# field 0.86 at 5 sigma vs 0.48 at 6 sigma, injection recall 81% at both.
# Re-measured 2026-11-25 with the honest tests (audit P10): 5 sigma finds 75% instead of
# 66% of planted brightenings, and after the ML model's check the fake candidates per field
# are the same (0.60 vs 0.57) -- but only if the model filters (ML_SORTING_MODE="filter").
# In shadow mode visitors would see 15 instead of 11 unfiltered fakes per field, so keep 6.0
# until filter mode is switched on, then set SPHEREX_DETECTION_SIGMA=5 with it.
DETECTION_SIGMA = _env("DETECTION_SIGMA", 6.0)
TARGET_FALSE_ALARMS_PER_FIELD = _env("TARGET_FALSE_ALARMS_PER_FIELD", 0.5)   # fake CANDIDATEs
MERGE_RADIUS_PX = 2
# Dipole (mover) pairing, step3_zogy.find_detections.  Lobe separation is
# limited by the fastest plausible proper motion over the epoch baseline, and
# the two lobes (one star) must have comparable strength.
DIPOLE_MAX_PM_ARCSEC_YR = _env("DIPOLE_MAX_PM_ARCSEC_YR", 25.0)
DIPOLE_SEP_PAD_PX = 2.0
DIPOLE_MAX_AMPLITUDE_RATIO = _env("DIPOLE_MAX_AMPLITUDE_RATIO", 2.0)
# A lobe above the detection cut may pair with an opposite lobe down to this many sigma
# (still within DIPOLE_MAX_AMPLITUDE_RATIO), so a mover whose fainter lobe misses the cut
# is still a mover (audit P9).  0 = off (both lobes must pass the cut).  Measured on the 18
# fields 2026-11-26, planted movers bright enough to see (S/N >= 7, 10-20"/yr): 56% -> 67%
# found (fast faint ones 23% -> 64%); fake candidates unchanged (0.57 per field after the
# model either way); brightening/fading -1 point.
DIPOLE_PARTNER_SIGMA = (_env("DIPOLE_PARTNER_SIGMA", 3.0) or None)
# Which co-adds are searched for changes (spherexlens/stacks.py, audit P18): "all" = the
# six-detector stack only; "all,blue,red" also searches D1-D3 and D4-D6, which finds changes
# seen in only part of the wavelength range (70 labelled real changes: 44 -> 56 found) but
# about doubles the raw detections.  On since v19 (30 Nov 2026): v19 was trained on the red/blue
# detections and three of its inputs are the stacks' S values, so it needs all three stacks.
DETECTION_STACKS = _env("DETECTION_STACKS", "all,blue,red", cast=str)
# How step3 scales the ZOGY significance map: "std" (original) or "robust"
# (MAD).  See step3_zogy.s_noise_scale; flipped to "robust" together with a
# null-test-calibrated threshold (execution plan, decision A, 2026-11-13).
ZOGY_S_NORMALISATION = os.environ.get("SPHEREX_ZOGY_S_NORMALISATION", "robust")
# ZOGY astrometric-noise term (Zackay et al. 2016, sec. 3.3), pixels per axis
# on the 3" grid.  0 = off (original).  Calibrated on the null test.
ZOGY_ASTROMETRIC_SIGMA_PX = _env("ZOGY_ASTROMETRIC_SIGMA_PX", 0.0)
# Triage + score the strongest MAX_TRIAGED_DETECTIONS; the dashboard lists the strongest
# MAX_SHOWN_DETECTIONS plus, in shadow mode, any further one the model scores as real
# (spherexlens/ml/serve.display_cap).  Listing only the 10 strongest by S/N hid every real
# change ranked lower, behind bright-star leftovers (audit P19, 2026-11-25).
MAX_TRIAGED_DETECTIONS = int(_env("MAX_TRIAGED_DETECTIONS", 50, int))
MAX_SHOWN_DETECTIONS = int(_env("MAX_SHOWN_DETECTIONS", 10, int))

# ---- solar-system objects --------------------------------------------------
ASTEROID_MATCH_FLOOR_ARCSEC = 9.0   # ~1.5 native pixels
ASTEROID_MATCH_MAX_ARCSEC = 60.0
ECLIPTIC_LATITUDE_WARN_DEG = 30.0   # |beta| below this: asteroids are common
SSOIS_AGREEMENT_ARCSEC = 15.0       # JPL vs SSOIS position must agree within
# JPL predictions fainter than this are below SPHEREx's single-exposure depth, so a
# positional "match" to one is a chance coincidence (seen: a V = 24 asteroid "matched"
# a star residual in M55).  Predictions without a V magnitude are still allowed.
ASTEROID_VMAG_LIMIT = _env("ASTEROID_VMAG_LIMIT", 20.5)

# ---- archives / network ----------------------------------------------------
# IRSA SIA2 search radius.  A point query (0.001 deg) still returns every exposure that
# covers the target and answers in seconds; 0.1 deg circles timed out under load
# (Nov 2026).  Exposures that only clip the field were rejected by select_exposures anyway.
SIA2_RADIUS_DEG = _env("SIA2_RADIUS_DEG", 0.001)
# Pick, per detector, exposures that see the target at the SAME wavelength in every
# epoch (SPHEREx's LVF puts a different wavelength on each detector position).  With
# arbitrary exposures a star's spectrum shows up as a fake brightness change: ordinary
# stars "changed" by -11 % (blue) to -29 % (red) in Baade's Window, and the whole field
# by up to -52 %; at matched wavelength every field's zero point is 1.00 +- 0.01.
MATCH_WAVELENGTH = os.environ.get("SPHEREX_MATCH_WAVELENGTH", "1") != "0"
MATCH_WAVELENGTH_MAX_DLNLAM = _env("MATCH_WAVELENGTH_MAX_DLNLAM", 0.012)
HTTP_TIMEOUT_S = _env("HTTP_TIMEOUT_S", 60.0)
HTTP_RETRIES = int(_env("HTTP_RETRIES", 3, int))
HTTP_BACKOFF_S = 2.0
GAIA_RELEASE = os.environ.get("SPHEREX_GAIA_RELEASE", "DR3")
GAIA_RUWE_MAX = 1.4

# ---- ML --------------------------------------------------------------------
ML_MODEL_DIR = os.environ.get("SPHEREX_ML_MODEL_DIR", "ml/models")
# Which real/bogus model scores detections.
#   "latest" (default) -- the model named in ml/models/LATEST.json: rb-v19-2026.11.30 (spherexlens/ml/v19.py),
#                         trained on 1,296 SPHEREx fields through the website's own path (all / blue / red
#                         stacks), real data only, labels checked with ATLAS; see ml/MODEL_CARD.md.
#   "v19"              -- the same v19 file, named explicitly.
#   "v18"              -- the previous model rb-v18-2026.11.25 (kept for comparison).
#   "v1"               -- the original model rb-2026.11.13-1 (kept for comparison).
# The model page (/api/model) and the metrics "classifier" block read the card that LATEST.json names, so
# they always describe the default model.  Every model only ranks: the KNOWN/CANDIDATE verdict never changes.
ML_MODEL = os.environ.get("SPHEREX_ML_MODEL", "latest").strip().lower()
ML_V19_FILE = "real_bogus-rb-v19-2026.11.30.joblib"
ML_V18_FILE = "real_bogus-rb-v18-2026.11.25.joblib"
ML_V1_FILE = "real_bogus-rb-2026.11.13-1.joblib"
# Tiers: score >= CANDIDATE -> shown as a candidate; REVIEW <= score < CANDIDATE -> "needs review" (vote queue).
# A bundle's own "tiers" win (v19: candidate 0.755, chosen on training data for <= 0.3 fake detections per
# field; review 0.5).  These are the v18 values, used for bundles without tiers: 0.5 flags ~2% of steady
# real stars, 0.2 ~5%.
ML_V18_CANDIDATE = _env("ML_V18_CANDIDATE", 0.5)
ML_V18_REVIEW = _env("ML_V18_REVIEW", 0.2)
# How the model's score is used next to the catalogue sorting (audit P2/P12):
#   "shadow"  (default) nothing a visitor sees moves; candidates get "model agrees" /
#             "model disagrees", and bright-star / mask artefacts the model scores
#             >= ML_ARTEFACT_REVIEW_CUT get "model: may be real";
#   "filter"  as shadow, and candidates the model rejects (< ML_AGREE_CUT) are shown
#             under "low confidence" instead of with the candidates;
#   "off"     no model check.
# Switch to "filter" only after the shadow record is clean (see the v19 report).
# ML_AGREE_CUT: "model agrees" threshold for bundles without tiers; a bundle's candidate tier wins.
ML_SORTING_MODE = os.environ.get("SPHEREX_ML_SORTING_MODE", "shadow").strip().lower()
ML_AGREE_CUT = _env("ML_AGREE_CUT", 0.5)
ML_ARTEFACT_REVIEW_CUT = _env("ML_ARTEFACT_REVIEW_CUT", 0.8)
ML_RANDOM_SEED = 20261113
SPHEREX_COLLECTION = os.environ.get("SPHEREX_COLLECTION", "spherex_dr1")   # IRSA retired QR2

# ---- asteroids (Phase 1.1: spherexlens.triage.asteroids) --------------------
# ASTEROID_MATCH_FLOOR_ARCSEC, ASTEROID_MATCH_MAX_ARCSEC,
# ECLIPTIC_LATITUDE_WARN_DEG and SSOIS_AGREEMENT_ARCSEC are defined above.
ASTEROID_MAX_QUERIES_PER_FIELD = int(_env("ASTEROID_MAX_QUERIES_PER_FIELD", 4, int))
ASTEROID_TIME_DEDUPE_DAYS = 0.01    # exposures closer than this share one query
ASTEROID_MATCH_UNC_K = 3.0          # match radius = k * position uncertainty
ASTEROID_KNOWN_PRIORITY = 3         # same tier as KNOWN_MOVER / KNOWN_VARIABLE
ASTEROID_POSSIBLE_PRIORITY = 2      # below CANDIDATE (1): likely an asteroid
ASTEROID_ONE_EPOCH_SIGMA = 3.0      # PSF-weighted excess that counts as "seen"
JPL_SB_IDENT_TIMEOUT_S = _env("JPL_SB_IDENT_TIMEOUT_S", 400.0)  # it is slow
SSOIS_MAX_BRACKET_DAYS = 2.0        # SSOIS images used for interpolation

# ---- PSF / ZODI (phase 1.3, 1.4) -------------------------------------------
# The PSF comes from each cutout's EPSF table (zone nearest the target,
# resampled to the 3" grid); PSF_SIGMA_PX_FALLBACK above is used only when a
# file has none.  PSF_SIZE_PX is the side of the resampled kernel (odd): the
# 33 x 33 ePSF at 1.24"/sample spans 41", i.e. ~14 grid pixels.
PSF_SIZE_PX = 15
SUBTRACT_ZODI = os.environ.get("SPHEREX_SUBTRACT_ZODI", "1") not in ("0", "false", "False")

# ---- exposure quality (phase 3.2, spherexlens/imaging.score_exposures) -----
# score = s_flag * s_noise * s_psf * s_astro, each a linear ramp from 1 (at or
# better than *_OK) to 0 (at or worse than *_BAD):
#   s_flag  -- fraction of pixels unusable (FLAGS & BAD_BITS, non-finite).
#              Real DR1 cutouts: 1-7 %.
#   s_noise -- pixel-to-pixel noise / sqrt(VARIANCE), relative to the median of
#              the same epoch, or to EQ_NOISE_ABS_REF (whichever is worse).
#              Real DR1 cutouts: 1.05-2.4 x the VARIANCE prediction.
#   s_psf   -- ePSF FWHM relative to the median of the same detector band.
#   s_astro -- multiplied by EQ_ASTRO_UNSOLVED when ASTRONETSOLVED is False and
#              by EQ_DQA_FAIL when L1DQAFLG/L2DQAFLG is not 'Pass'.
# Exposures scoring below EXPOSURE_QUALITY_MIN are left out of the co-add; an
# epoch is never emptied (its best exposure is kept, with a reason).
EXPOSURE_QUALITY_MIN = _env("EXPOSURE_QUALITY_MIN", 0.3)
EQ_FLAG_OK, EQ_FLAG_BAD = 0.15, 0.60
EQ_NOISE_OK, EQ_NOISE_BAD = 1.5, 3.0
EQ_NOISE_ABS_REF = 2.5
# What an exposure's noise is compared with (spherexlens/imaging.score_exposures):
#   "band"  -- the median of the SAME detector's exposures in this co-add (they see the same
#              stars, so crowding cancels; only a genuinely bad exposure stands out)
#   "epoch" -- the old rule: the epoch median of all detectors, or EQ_NOISE_ABS_REF, whichever
#              is worse.  Neighbour-pixel differences do not remove stars, so in crowded fields
#              the "noise" is 14-20x the VARIANCE prediction and whole detectors were dropped
#              (2026-11-26: Proxima Cen kept D5-D6 only, SgrA* one detector, Bulge_East D5-D6).
EQ_NOISE_REFERENCE = _env("EQ_NOISE_REFERENCE", "band", cast=str)
EQ_PSF_OK, EQ_PSF_BAD = 1.3, 2.0
EQ_ASTRO_UNSOLVED = 0.2
EQ_DQA_FAIL = 0.5

# ---- artefact masks (phase 3.3) --------------------------------------------
# Detector-edge mask: detections within EDGE_MASK_PX target pixels of any
# exposure footprint edge (where the co-add weight jumps) are MASK_ARTEFACT.
EDGE_MASK_PX = int(_env("EDGE_MASK_PX", 4, int))
# Bright-star cross: arms along each exposure's detector rows/columns (SPHEREx
# is unobscured, so no spider spikes; bleed/crosstalk run along the readout
# axes), SPIKE_LENGTH_FACTOR x the bright-star mask radius long.
SPIKE_LENGTH_FACTOR = 2.5
SPIKE_HALF_WIDTH_ARCSEC = 6.2       # one native pixel
# ---- production (Phase 9) --------------------------------------------------
# Serving limits for the public API.  They never change a science result, so
# they live in a class: version.config_hash() hashes only UPPER-CASE module
# names, and a dashboard's config_hash must not differ between a laptop and
# Cloud Run.  Read them as config.Production.MAX_CONCURRENT_JOBS etc.
class Production:
    ENABLED = (os.environ.get("SPHEREX_ENV", "").lower() == "production"
               or bool(os.environ.get("K_SERVICE")))       # set by Cloud Run
    MAX_LIVE_SLOTS = int(_env("MAX_LIVE_SLOTS", 12, int))     # per live request
    MAX_FIELD_SIZE_DEG = _env("MAX_FIELD_SIZE_DEG", 0.5)      # "Open any field"
    FIELD_NAME_MAX_LEN = int(_env("FIELD_NAME_MAX_LEN", 80, int))
    MAX_CONCURRENT_JOBS = int(_env("MAX_CONCURRENT_JOBS", 1, int))
    MAX_QUEUED_JOBS = int(_env("MAX_QUEUED_JOBS", 8, int))
    MAX_JOBS_PER_CLIENT = int(_env("MAX_JOBS_PER_CLIENT", 2, int))
    JOB_RESULT_TTL_S = _env("JOB_RESULT_TTL_S", 1800.0)
    JOB_TIMEOUT_S = _env("JOB_TIMEOUT_S", 900.0)              # running job budget
    REQUEST_TIMEOUT_S = _env("REQUEST_TIMEOUT_S", 30.0)       # snapshot-API reads
    HEALTH_PROBE_TIMEOUT_S = _env("HEALTH_PROBE_TIMEOUT_S", 4.0)
    HEALTH_PROBE_TTL_S = _env("HEALTH_PROBE_TTL_S", 300.0)
    SNAPSHOT_MAX_AGE_H = _env("SNAPSHOT_MAX_AGE_H", 36.0)     # health: stale after
    VOTE_RATE_PER_MIN = int(_env("VOTE_RATE_PER_MIN", 30, int))
    VOTES_QUEUE_CACHE_S = _env("VOTES_QUEUE_CACHE_S", 180.0)
    CONE_MAX_SR_DEG = 1.0                                     # IVOA SCS cap

# ---- asteroid check time box (integration) ---------------------------------
# Web requests wait at most this long for JPL sb_ident (1-5 min per query);
# 0 = wait for every answer.  cloud_refresh.py sets 0 for published snapshots.
ASTEROID_TIME_BOX_S = _env("ASTEROID_TIME_BOX_S", 25.0)

# ---- eval (Phase 4: spherexlens/eval) -------------------------------------
EVAL_DIR = os.environ.get("SPHEREX_EVAL_DIR", "eval")
EVAL_NULL_SPLITS = int(_env("EVAL_NULL_SPLITS", 3, int))      # random halves per epoch/band
# "website": each epoch's exposures are split per detector band into two halves and each
# half is co-added ACROSS all bands -- the same multi-detector co-add the website compares.
# "band": the original test (two halves of ONE band, typically 1 exposure vs 1), which is
# noisier than anything the website does (audit P3, 2026-11-25).
EVAL_NULL_MODE = os.environ.get("SPHEREX_EVAL_NULL_MODE", "website")
# Usable sky for the evaluation: pixels where at most this fraction of the detector bands
# was lost to mask matching (the website compares a pixel on whatever bands remain).
EVAL_MAX_EXCLUDED_FRAC = _env("EVAL_MAX_EXCLUDED_FRAC", 0.5)
# Also score the empty-sky test's fake candidates with the website's model, so the Accuracy
# page can show the fake rate before and after the model check (filter mode).
EVAL_NULL_MODEL_CHECK = os.environ.get("SPHEREX_EVAL_NULL_MODEL_CHECK", "1") not in ("0", "false", "")
EVAL_NULL_PEAK_FLOOR = 3.0          # null |S| extrema recorded down to this
EVAL_MATCH_TOLERANCE_PX = 1.5       # strict injection: detection within this
EVAL_INJECT_SNR_GRID = (3, 5, 7, 10, 15, 20)   # PSF-matched single-epoch SNR
EVAL_INJECT_MU_GRID = (2, 5, 10, 20)           # arcsec / yr
EVAL_INJECT_TRIALS = int(_env("EVAL_INJECT_TRIALS", 20, int))  # per (snr, mu, category)
EVAL_INJECT_PER_IMAGE = 6           # sources injected into one image pair
EVAL_INJECT_MIN_SEP_PX = 35         # > step3 max_sep_px so injections never pair
EVAL_EDGE_MARGIN_PX = 12            # injections / answer key stay this far from edges
EVAL_BOOTSTRAP = int(_env("EVAL_BOOTSTRAP", 1000, int))
# A mover's two lobes cancel when it moves less than its PSF, but nearby high-PM stars are
# bright in the infrared (S/N in the hundreds), so a 2" shift still leaves a strong dipole.
# 5" (the old value) left no real mover in any field (audit P7, 2026-11-25).
ANSWER_KEY_MIN_DISPLACEMENT_ARCSEC = 2.0
ANSWER_KEY_GAIA_GMAG_MAX = 16.0     # bright enough for a SPHEREx dipole
ANSWER_KEY_VSX_AMPLITUDE_MIN = 0.5  # mag
ANSWER_KEY_VSX_MAG_MAX = 14.0       # brightest catalogued magnitude
ANSWER_KEY_MATCH_PX = 2.0           # catalogue astrometry is looser than injections
BH_FDR_Q = 0.05
# How the eval normalises the ZOGY S map: "pipeline" = exactly as step3 does
# (S / S.std(), which bright-star residuals inflate), "robust" = additionally
# rescale so the MAD of S is 1 (what a noise-limited S map would have).
EVAL_S_NORMALISATION = os.environ.get("SPHEREX_EVAL_S_NORMALISATION", "pipeline")   # pipeline = step3 (now robust)
# Injection SNR definition: "smap" = the signal the planted source produces in the
# difference map S itself (calibrated per field with test sources), so "S/N 5" is
# equally hard in every field.  "empirical" (matched-filter SNR against the image's own
# scatter) made planted sources 10-70x brighter than labelled in busy fields, because
# galaxy and star structure counted as noise; "psf" (against VARIANCE) made them ~5x
# fainter.  Measured on the 18 fields 2026-11-25: nominal S/N 10 reads 9.1-11.2 in S
# with "smap", 2.4-670 with "empirical".
EVAL_SNR_MODE = os.environ.get("SPHEREX_EVAL_SNR_MODE", "smap")

# ---- ml (Phase 5: spherexlens/ml) -----------------------------------------
ML_DATA_DIR = os.environ.get("SPHEREX_ML_DATA_DIR", "ml/data")
ML_HELDOUT_FIELD_FRACTION = 0.2     # fields never used for training/calibration
ML_CV_FOLDS = 5
ML_UNCERTAIN_LOW = 0.35             # 0.35 < P(real) < 0.65 -> "uncertain"
ML_UNCERTAIN_HIGH = 0.65
ML_DECISION_THRESHOLD = 0.5
ML_N_REASONS = 3
ML_FEATURE_RADIUS_PX = 3            # masked fraction / chi2 window
ML_BRIGHT_STAR_GMAG = 16.0          # "nearest bright Gaia star" cut
ML_FEATURE_CACHE = os.environ.get("SPHEREX_ML_FEATURE_CACHE", "1") not in ("0", "false", "")
ML_MIN_PER_CLASS = 10               # real/bogus training refuses below this per class
ML_SPECTRAL_MIN_PER_CLASS = 20      # spectral classifier refuses to train below this


# ---- eval threshold loader (Phase 4.4) -------------------------------------
# When `python -m spherexlens.eval.threshold` (or eval.run) has written
# eval/threshold.json, its null-test-calibrated sigma replaces the 5.0
# default -- unless SPHEREX_DETECTION_SIGMA is set, which always wins.
def _load_eval_threshold(path=None):
    import json
    if os.environ.get("SPHEREX_DETECTION_SIGMA"):
        return None
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                EVAL_DIR, "threshold.json")
    try:
        with open(path) as f:
            sigma = float(json.load(f)["sigma"])
    except Exception:
        return None
    return sigma if 2.0 <= sigma <= 20.0 else None


EVAL_THRESHOLD_SIGMA = _load_eval_threshold()
if EVAL_THRESHOLD_SIGMA is not None:
    DETECTION_SIGMA = EVAL_THRESHOLD_SIGMA

# ---- ingest (Phase 2.1-2.3, 3.1, 3.4, 3.5) -- spherexlens/ingest/ ---------
# SPHEREx Level-2 files in the public AWS bucket (anonymous HTTPS, S3 REST).
# Layout: <release>/level2/<planning period>/<l2b version>/<detector 1-6>/
#         level2_<period>_<obs seq>_<exp>D<det>_spx_<l2b version>.fits
SPHEREX_S3_ENDPOINT = "https://nasa-irsa-spherex.s3.amazonaws.com"
# Gaia mirrors tried in order by spherexlens.ingest.gaia.fetch_gaia_with_fallback
GAIA_MIRRORS = ("irsa", "mast", "vizier")
MAST_INVOKE_URL = "https://mast.stsci.edu/api/v0/invoke"
# CADC ObsCore TAP (registry ivo://cadc.nrc.ca/argus); NEOSSat as CADC lists it
CADC_TAP_SYNC = "https://ws.cadc-ccda.hia-iha.nrc-cnrc.gc.ca/argus/sync"
NEOSSAT_COLLECTION = "NEOSSAT"
NEOSSAT_STAMP_SNR = 5.0             # aperture SNR for "source seen in a stamp"
# /api/coverage and the "coverage" enricher
COVERAGE_TIMEOUT_S = _env("COVERAGE_TIMEOUT_S", 20.0)        # per archive, API
COVERAGE_ENRICH_BUDGET_S = _env("COVERAGE_ENRICH_BUDGET_S", 3.0)   # dashboard
COVERAGE_CACHE_TTL_S = 86400
COVERAGE_RADIUS_DEG = 0.1
COVERAGE_MAX_RADIUS_DEG = 1.0
WISEVIEW_SIZE_ARCSEC = 176
