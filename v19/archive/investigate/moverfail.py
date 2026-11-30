"""Movers that move enough to resolve (mu 10/20 "/yr) but are missed: is anything detected at the new position
(wrong kind = pairing failure) or nothing at all (too faint)? Uses the eval's own injection."""
import sys, json, math, collections, numpy as np
sys.path.insert(0, r"C:/Users/User/spherex-lens")
from spherexlens.eval import harness, injection as I
res = {}
for t in ["TRAPPIST_1", "Quasar_3C273", "Epsilon_Indi_B", "Andromeda_M31", "Sombrero_M104"]:
    f = harness.load_field("data_cache", t); ea, eb = harness.deep_pair(f); ctx = harness.run_pair(f, ea, eb)
    c = collections.Counter()
    def on_run(dets, D, S, srcs):
        for s in srcs:
            m = I.match_detection(dets, s["x2"], s["y2"], "dipole")
            if m is not None: c["found_dipole"] += 1; continue
            near = [d for d in dets if (p := harness.detection_position(d)) and math.hypot(p[1]-s["x2"], p[0]-s["y2"]) <= 1.5]
            if near: c["found_as_" + near[0].get("kind", "?")] += 1; continue
            y, x = int(round(s["y2"])), int(round(s["x2"]))
            peak = float(np.nanmax(S[max(y-1,0):y+2, max(x-1,0):x+2]))
            c["nothing_peakS>=6" if peak >= 6 else "nothing_peakS<6"] += 1
    I.run_strict_injection(ctx["stacks"][ea], ctx["stacks"][eb], ctx["noise_maps"][ea], ctx["noise_maps"][eb],
                           psf=ctx["psf"], snr_grid=[7, 10, 15], mu_grid=[10, 20], categories=("mover",), n_trials=20,
                           dt_years=ctx["dt_years"], pixscale=f["pixscale"], on_run=on_run)
    res[t] = dict(c); print(t, f"dt={ctx['dt_years']:.2f}yr", dict(c), flush=True)
json.dump(res, open(r"C:/Users/User/spherex-ml/v19/investigate/moverfail.json", "w"), indent=1)
