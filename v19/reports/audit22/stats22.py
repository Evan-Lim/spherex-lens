"""Audit numbers for cand22 (written to audit22/stats22.json)."""
import json, glob, collections, sys, os
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/../train21"); os.chdir(os.path.dirname(os.path.abspath(__file__)) + "/../train21")
import train21 as T21, train_v19b as B
from sklearn.metrics import roc_auc_score
O = B.old_rows(); SEEN = set(O["group"][O["src"] == "real_old"].tolist())
R, nreal = T21.load_web()
raw = [r for f in sorted(glob.glob("out/a21_*.json")) for r in json.load(open(f))["rows"] if r["label"] in ("changed_real", "steady", "steady_cat", "catalogued_quiet")]
src = np.array([r["src"] for r in R]); ri = np.where(src == "real")[0]
p22 = np.load("results/cand22_oof.npy")[:len(R)]; p18 = np.array([np.nan if r["p18"] is None else r["p18"] for r in R], float)
y = np.array([R[i]["y"] for i in ri]); g = np.array([R[i]["group"] for i in ri]).astype(str); reg = np.array([R[i]["region"] for i in ri]).astype(str)
q22, q18 = p22[ri], p18[ri]; un = ~np.isin(g, list(SEEN))
lab = np.array([r["label"] for r in raw]); how = np.array([r["how"] for r in raw]); gm = np.array([r["gmag"] if r["gmag"] is not None else np.nan for r in raw], float)
star = np.array([R[i]["star"] for i in ri]); vcl = np.array([r["vclass"] or "" for r in raw]); kind = np.array([r["kind"] or "" for r in raw]); stk = np.array([r["stack"] for r in raw])
S = {}
# A population
S["rows"] = {"real_rows": int(len(ri)), "fake_rows": int((src == "fake").sum()), "sim_rows_in_training": 84354,
             "fields": int(len(set(g))), "fake_fields": len(nreal)}
S["by_region"] = {}
for rg in sorted(set(reg)):
    m = reg == rg
    S["by_region"][rg] = {"fields": int(len(set(g[m]))), "rows": int(m.sum()), "changed_stars": int(len(set(star[m & (y == 1)]))),
                          "not_changed_stars": int(len(set(star[m & (y == 0)]))), "labels": dict(collections.Counter(lab[m]))}
S["label_source"] = {l: dict(collections.Counter(how[lab == l])) for l in sorted(set(lab))}
rps = collections.Counter(star); top = rps.most_common(5)
S["rows_per_star"] = {"median": float(np.median(list(rps.values()))), "max": top[0][1], "top5": top}
S["changed_vclass"] = dict(collections.Counter(vcl[y == 1]).most_common(6))
S["changed_kind"] = dict(collections.Counter(kind[y == 1])); S["changed_stack"] = dict(collections.Counter(stk[y == 1]))
S["gmag_median"] = {"changed": float(np.nanmedian(gm[y == 1])), "not_changed": float(np.nanmedian(gm[y == 0]))}
# yield per field kind (changed stars per field)
S["yield_changed_per_field"] = {rg: round(v["changed_stars"] / max(v["fields"], 1), 2) for rg, v in S["by_region"].items()}
# B shortcuts on unseen rows: one simple input alone predicting changed
def auc(a, m):
    m = m & np.isfinite(a)
    return round(float(roc_auc_score(y[m], a[m])), 3) if len(set(y[m])) == 2 else None
S["single_input_auc_unseen"] = {"gmag": auc(-gm, un), "is_catalogued_LPV": auc((vcl == "LPV").astype(float), un),
                               "is_monopole": auc((kind == "monopole").astype(float), un), "snr": auc(np.array([r["snr"] for r in raw], float), un),
                               "v18": auc(q18, un), "cand22": auc(q22, un)}
nc = y == 0
S["lmc_shortcut_auc"] = {"v18": round(float(roc_auc_score((reg[nc] == "LMC").astype(int), np.nan_to_num(q18[nc]))), 3),
                         "cand22": round(float(roc_auc_score((reg[nc] == "LMC").astype(int), q22[nc])), 3)}
# C calibration on unseen rows (row level)
bins = [0, .1, .2, .3, .4, .5, .6, .7, .8, .9, 1.01]
cal = {}
for name, q in (("v18", q18), ("cand22", q22)):
    rows = []
    for a, b in zip(bins[:-1], bins[1:]):
        m = un & (q >= a) & (q < b)
        rows.append([f"{a:.1f}-{min(b,1):.1f}", int(m.sum()), round(float(y[m].mean()), 3) if m.sum() else None])
    cal[name] = rows
S["calibration_unseen"] = cal
# D misses on unseen at cut 0.39 (star level)
cut = 0.39
miss = collections.defaultdict(list)
for k in np.where(un & (y == 1))[0]:
    miss[star[k]].append(k)
missed = [s for s, ks in miss.items() if not any(q22[k] >= cut for k in ks)]
mk = [max(miss[s], key=lambda k: q22[k]) for s in missed]
S["missed_unseen"] = {"n": len(missed), "of": len(miss), "by_region": dict(collections.Counter(reg[mk])),
                      "by_label_source": dict(collections.Counter(how[mk])), "snr_median": float(np.median([raw[k]["snr"] for k in mk])),
                      "found_snr_median": float(np.median([raw[k]["snr"] for s, ks in miss.items() if s not in missed for k in [max(ks, key=lambda k: q22[k])]])),
                      "gmag_median": float(np.nanmedian(gm[mk]))}
# E fakes per website field
cat = np.array([r["cat"] for r in R]); area = np.array([r["area"] or 0 for r in R], float); gg = np.array([r["group"] for r in R]).astype(str)
def ff(q, c):
    m = (src == "fake") & np.isin(cat, list(T21.WEB)) & (np.nan_to_num(q, nan=-1) >= c)
    return {f: round(float(area[m & (gg == f)].sum() / nreal[f]), 2) for f in sorted(nreal)}
S["fakes_per_field"] = {"v18@0.5": ff(p18, .5), "cand22@0.39": ff(p22, cut)}
json.dump(S, open("../audit22/stats22.json", "w"), indent=1, default=str)
print(json.dumps(S, indent=1, default=str))
