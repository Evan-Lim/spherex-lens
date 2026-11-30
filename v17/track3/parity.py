"""Rebuild a few v16 asteroid-exam fields from the surviving cut-outs; compare features to realexam_ast_no19_k."""
import glob, os, sys, json, warnings
warnings.filterwarnings("ignore")
import t3common as T
from t3common import np
from astropy.io import fits
from astropy.wcs import WCS
SB = r"C:\Users\User\spherex-ml\v16\sandbox_v16\mlsandbox"
import step1_ingest
import build3 as B
B.OUT = os.path.join(T.HERE, "parity"); os.makedirs(B.OUT, exist_ok=True)
names = sys.argv[1:]
for nm in names:
    a = os.path.join(SB, "astcache", nm + "_A.fits"); bl = glob.glob(os.path.join(SB, "astcache", nm + "_B_*.fits"))
    if not bl: print(nm, "no B"); continue
    b = bl[0]
    ha, hb = fits.getheader(a, 1), fits.getheader(b, 1)
    w = WCS(ha); ra, dec = [float(v) for v in w.pixel_to_world_values((ha["NAXIS1"] - 1) / 2, (ha["NAXIS2"] - 1) / 2)]
    exps = sorted([(ha["MJD-AVG"], a, ha), (hb["MJD-AVG"], b, hb)])
    ex = [{"path": p, "epoch": i + 1, "band": f"SPHEREx-D{h['DETECTOR']}", "mjd": m, "obs_id": h["OBSID"]} for i, (m, p, h) in enumerate(exps)]
    cp = os.path.join(T.CACHE, f"cats_parity_{nm}.json")
    if os.path.exists(cp): cats = json.load(open(cp))
    else:
        cats = step1_ingest.download_catalogs(ra, dec, 15); T.jdump(cats, cp)
    spec = {"name": nm, "ra": ra, "dec": dec, "exposures": ex, "catalogs": cats, "asteroids": {}, "band": ex[0]["band"]}
    print(B.build(spec))
    new = np.load(os.path.join(B.OUT, nm + ".npz")); old = np.load(os.path.join(SB, "realexam_ast_no19_k", nm + ".npz"))
    print("  n old/new:", len(old["y"]), len(new["y"]))
    for i in range(len(old["y"])):
        cand = np.where(new["kind"] == old["kind"][i])[0]
        if not len(cand): print("   old row", i, "no match"); continue
        j = cand[np.argmin(np.abs(new["X"][cand, 0] - old["X"][i, 0]))]
        dx = {k: float(np.nanmax(np.abs(np.nan_to_num(new[k][j].astype(float), nan=-9) - np.nan_to_num(old[k][i].astype(float), nan=-9)))) for k in ("X", "CF", "COL")}
        ds = float(np.abs(new["stamps"][j].astype(float) - old["stamps"][i].astype(float)).max())
        print(f"   old {i} snr {old['X'][i,0]:.1f} -> new {j} snr {new['X'][j,0]:.1f}  maxdiff X {dx['X']:.3g} CF {dx['CF']:.3g} COL {dx['COL']:.3g} stamp {ds:.3g}")
