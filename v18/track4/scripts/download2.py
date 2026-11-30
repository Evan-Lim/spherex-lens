"""Download the new (QR3) exposures as 0.16 deg cut-outs from the public S3 bucket (s3cut.py), patch priority order.
Layers kept: IMAGE, FLAGS, VARIANCE, WCS-WAVE (as the v16 fullcache; no ZODI/EPSF -> same Gaussian-PSF path in step2).
Resumable; writes track4/cache/<patch>/rows.json (fullcache rows with abs paths + new rows) after each patch.
usage: download2.py [patch ...]"""
import os, sys, json, time, faulthandler
from concurrent.futures import as_completed, TimeoutError as FTE
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import s3cut
from astropy.io import fits
from astropy.wcs import WCS
T4 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FULL = os.path.join(r"C:/Users/User/spherex-ml", "v16", "sandbox_v16", "mlsandbox", "fullcache")
CACHE = os.path.join(T4, "cache")
L = json.load(open(os.path.join(T4, "sia", "listing.json")))
PRIORITY = ["Baades_Window", "Bulge_East", "Bulge_Plaut", "Bulge_South", "M22", "M4", "M55", "SgrA_star", "Bulge_North", "Bulge_West",
            "Lagoon_M8", "Ophiuchus_Plane", "Proxima_Cen", "Orion_M42", "Kepler_Field", "R_Draconis", "Betelgeuse", "RW_Aurigae",
            "Barnards_Star", "Crab_M1", "Sirius", "Pleiades_M45", "Andromeda_M31", "SMC_Bar", "SMC_Wing", "LMC_Bar_W", "LMC_Bar_E",
            "LMC_South", "LMC_North", "Ring_M57", "Epsilon_Indi_B", "Whirlpool_M51", "TRAPPIST_1", "Sombrero_M104", "Quasar_3C273",
            "Ecl_000", "Ecl_030", "Ecl_180", "Ecl_210", "Ecl_330", "Ecl_150", "WISE_0855"]
ROWPOOL = ThreadPoolExecutor(64)
KEEP = ("PRIMARY", "IMAGE", "FLAGS", "VARIANCE", "WCS-WAVE")


def strip(fn):
    """IRSA cut-outs fetched before the switch carry ZODI + EPSF; drop them for parity with the fullcache."""
    with fits.open(fn) as h:
        names = [x.name for x in h]
        if all(n in KEEP for n in names):
            return
        hl = fits.HDUList([x.copy() for x in h if x.name in KEEP])
    hl.writeto(fn + ".part", overwrite=True); os.replace(fn + ".part", fn)


def validate(fn, ra, dec, margin=12):
    with fits.open(fn) as h, s3cut.WCSLOCK:
        ny, nx = h["IMAGE"].data.shape
        x, y = WCS(h["IMAGE"].header).all_world2pix([[ra, dec]], 0, quiet=True)[0]
    if not (margin <= x <= nx - 1 - margin and margin <= y <= ny - 1 - margin):
        return f"target outside cutout ({x:.0f},{y:.0f} of {nx}x{ny})"
    return "ok"


def one(job):
    patch, r = job
    d = os.path.join(CACHE, patch); os.makedirs(d, exist_ok=True)
    fn = os.path.join(d, os.path.basename(r["url"]).replace(".fits", "_cut.fits"))
    bad = fn + ".bad"
    if os.path.exists(bad):
        return patch, r, None, open(bad).read()
    if os.path.exists(fn):
        try:
            strip(fn)
        except Exception:
            os.remove(fn)
    if not os.path.exists(fn):
        try:
            s3cut.cutout(r["url"], L[patch]["ra"], L[patch]["dec"], 0.16, fn, ROWPOOL)
        except Exception as e:
            msg = f"failed {type(e).__name__}: {e}"
            if isinstance(e, (ValueError, FileNotFoundError)):
                open(bad, "w").write(msg)
            return patch, r, None, msg
    v = validate(fn, L[patch]["ra"], L[patch]["dec"])
    return patch, r, (fn if v == "ok" else None), v


def write_rows(p, got):
    J = json.load(open(os.path.join(FULL, p, "rows.json")))
    rows = [dict(r, file=os.path.join(FULL, p, r["file"]), coll="spherex_dr1") for r in J["rows"]]
    rows += [dict(file=fn, url=r["url"], obs_id=r["obs_id"], t_min=r["t_min"], band=r["band"], em_min=r["em_min"], em_max=r["em_max"],
                  coll=r["coll"]) for r, fn in got]
    os.makedirs(os.path.join(CACHE, p), exist_ok=True)
    json.dump(dict(target=p, ra=J["ra"], dec=J["dec"], size_deg=0.16, rows=rows, n_new=len(got)), open(os.path.join(CACHE, p, "rows.json"), "w"), indent=0)


if __name__ == "__main__":
    names = sys.argv[1:] or [p for p in PRIORITY if p in L]
    t0 = time.time()
    faulthandler.dump_traceback_later(900, repeat=True, file=open(os.path.join(T4, "logs", "download2.stacks"), "w"))
    ex = ThreadPoolExecutor(6)
    if True:
        for p in names:
            jobs = [(p, r) for r in L[p]["new"]]
            got, fails = [], {}
            futs = {ex.submit(one, j): j for j in jobs}
            try:
                for f in as_completed(futs, timeout=120 + 20 * len(jobs)):
                    patch, r, fn, st = f.result()
                    if fn:
                        got.append((r, fn))
                    else:
                        fails[r["url"]] = st
            except FTE:
                for f, j in futs.items():
                    if not f.done():
                        fails[j[1]["url"]] = "timeout"
                ex = ThreadPoolExecutor(6)           # abandon stuck threads
            write_rows(p, got)
            print(time.strftime("%H:%M:%S"), p, "new", len(jobs), "ok", len(got), "fail", len(fails), list(fails.values())[:3],
                  round(time.time() - t0), "s", flush=True)
    print("DONE", flush=True)
