"""Uses the eval's own run_strict_injection (brightening only). For every planted source records the S value
the pipeline produces at it. Nominal S/N vs measured S shows where signal is lost before the 6 sigma cut."""
import re, sys, json, numpy as np
sys.path.insert(0, r"C:/Users/User/spherex-lens")
import config, os
MODE = os.environ.get("MODE", "psf")
from spherexlens.eval import harness, injection as I
rec = {}
for l in open(r"C:/Users/User/spherex-lens/logs/eval_fixed_20261125.log"):
    m = re.match(r"eval: ([^:]+): .*injection recall ([0-9.]+)", l)
    if m: rec[m.group(1)] = float(m.group(2))
out = []
for t in sorted(rec):
    f = harness.load_field("data_cache", t); ea, eb = harness.deep_pair(f)
    ctx = harness.run_pair(f, ea, eb)
    vals = {5: [], 10: []}
    def on_run(dets, D, S, srcs):
        for s in srcs:
            y, x = int(round(s["y"])), int(round(s["x"]))
            vals[s["snr"]].append(float(np.nanmax(S[max(y-1,0):y+2, max(x-1,0):x+2])))
    r = I.run_strict_injection(ctx["stacks"][ea], ctx["stacks"][eb], ctx["noise_maps"][ea], ctx["noise_maps"][eb],
                               psf=ctx["psf"], snr_grid=[5, 10], categories=("brightening",), n_trials=30, snr_mode=MODE,
                               dt_years=ctx["dt_years"], pixscale=f["pixscale"], on_run=on_run)
    row = dict(field=t, recall_all=rec[t], S_at_5=round(float(np.median(vals[5])), 2), S_at_10=round(float(np.median(vals[10])), 2),
               rec_5=[c["recall"] for c in r["grid"] if c["snr"] == 5][0], n_exp=ctx["n_exposures"][ea])
    out.append(row); print(row, flush=True)
r = np.array([o["recall_all"] for o in out]); x = np.array([o["S_at_10"] for o in out])
print("corr S_at_10 vs recall", round(float(np.corrcoef(x, r)[0, 1]), 2))
json.dump(out, open(r"C:/Users/User/spherex-ml/v19/investigate/snrloss_" + MODE + ".json", "w"), indent=1)
