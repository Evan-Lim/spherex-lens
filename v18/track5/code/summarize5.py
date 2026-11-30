"""All Track 5 numbers -> track5/summary.json (+ printed).  SUMMARY.md is written from it by write_summary5.py."""
import glob
import json
import os
from collections import Counter, defaultdict

import numpy as np

import t5
import label5


def vbin(v):
    if not np.isfinite(v):
        return "nan"
    for lo, hi in ((0, 14), (14, 15), (15, 16), (16, 17), (17, 18), (18, 18.5), (18.5, 19.01)):
        if lo <= v < hi:
            return f"{lo}-{hi:g}" if hi < 19 else "18.5-19"
    return ">19"


def base_rates(files, nper=40, seed=0):
    """chance rate of each artefact glitch_type in a r<=2 px core at random cut-out positions (one exposure)."""
    rng = np.random.default_rng(seed)
    cnt = Counter(); N = 0
    for f in files:
        name = os.path.basename(f)[:-4]
        sp = None
        for d in (os.path.join(t5.HERE, "specs"), os.path.join(t5.T3, "specs2")):
            if os.path.exists(os.path.join(d, name + ".json")):
                sp = json.load(open(os.path.join(d, name + ".json"))); break
        if sp is None:
            continue
        for x in sp["exposures"]:
            try:
                fl, w = label5.load_exposure(x["path"])
            except Exception:
                continue
            H, W = fl.shape
            for _ in range(nper):
                yy, xx = rng.integers(5, H - 5), rng.integers(5, W - 5)
                v = 0
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        if dx * dx + dy * dy <= 4:
                            v |= int(fl[yy + dy, xx + dx])
                N += 1; cnt[label5.glitch_type_of(v & t5.ARTEFACT_MASK)] += 1
    return {k: v / N for k, v in cnt.items()}, N


def main():
    S = {}
    files = sorted(glob.glob(os.path.join(t5.HERE, "astexam8", "*.npz")))
    rows = defaultdict(list)
    fields = []
    for f in files:
        z = np.load(f)
        n = len(z["y"])
        fields.append(dict(name=os.path.basename(f)[:-4], group=str(z["group"]), sky=str(z["sky_group"]), band=str(z["band"]),
                           origin=str(z["field_origin"]), checked=bool(z["partner_asteroids_checked"]), n=n))
        if n == 0:
            continue
        for k in ("y", "src", "kind", "vmag", "detector", "glitch_type", "glitch_rule", "glitch_conf", "ast_side", "flux_epoch", "designation"):
            rows[k].append(z[k])
        rows["origin"].append(np.array([str(z["field_origin"])] * n))
        rows["group"].append(np.array([str(z["group"])] * n))
        rows["field"].append(np.array([os.path.basename(f)[:-4]] * n))
    R = {k: np.concatenate(v) for k, v in rows.items()}
    F = fields
    S["fields"] = {"total": len(F), "astexam7_origin": sum(f["origin"] == "astexam7" for f in F),
                   "new": sum(f["origin"] == "track5" for f in F), "empty": sum(f["n"] == 0 for f in F),
                   "partner_checked": sum(f["checked"] for f in F)}
    g_old = {f["group"] for f in F if f["origin"] == "astexam7"}; g_new = {f["group"] for f in F if f["origin"] == "track5"}
    S["frame_pairs"] = {"total": len(g_old | g_new), "astexam7": len(g_old), "new": len(g_new - g_old),
                        "sky_groups": len({f["sky"] for f in F})}
    S["fields_by_detector"] = dict(Counter(f["band"][-2:] for f in F))
    S["rows"] = int(len(R["y"]))
    S["rows_by_src"] = {str(k): int(v) for k, v in sorted(Counter(R["src"].tolist()).items())}
    ast = R["y"] == 1
    S["asteroids"] = {"total": int(ast.sum()),
                      "by_detector": {f"D{d}": int((ast & (R["detector"] == d)).sum()) for d in range(1, 7)},
                      "by_V": dict(sorted(Counter(vbin(v) for v in R["vmag"][ast]).items())),
                      "by_sign": {"dipole": int((ast & (R["kind"] == 0)).sum()), "+blob": int((ast & (R["kind"] == 1)).sum()),
                                  "-blob": int((ast & (R["kind"] == 2)).sum()), "other": int((ast & (R["kind"] == 3)).sum())},
                      "by_epoch_side": dict(Counter(R["ast_side"][ast].tolist())),
                      "by_origin": dict(Counter(R["origin"][ast].tolist())),
                      "unique_objects": int(len(set(R["designation"][ast].tolist())))}
    S["asteroids"]["by_detector_sign"] = {f"D{d}": {s: int((ast & (R["detector"] == d) & (R["kind"] == k)).sum()) for s, k in (("+", 1), ("-", 2), ("dipole", 0))} for d in range(1, 7)}
    S["steady"] = int((R["src"] == 26).sum())
    S["uncertain_asteroid_rows"] = int((R["src"] == 27).sum())
    # partner-epoch findings on the OLD fields vs astexam7 labels
    old_unl = 0; part_hits = Counter(); now_ast = 0
    for f in F:
        if f["origin"] != "astexam7" or f["n"] == 0:
            continue
        a7p = os.path.join(t5.T3, "astexam7", f["name"] + ".npz")
        fix = os.path.join(t5.HERE, "raw8_t3fix", f["name"] + ".npz")
        a7 = np.load(fix if os.path.exists(fix) else a7p)
        z = np.load(os.path.join(t5.HERE, "astexam8", f["name"] + ".npz"))
        if len(a7["src"]) != len(z["src"]):
            continue
        unl = a7["y"] == -1
        old_unl += int(unl.sum())
        hit = unl & (z["ast_side"] == "partner")
        for s_ in z["src"][hit]:
            part_hits[int(s_)] += 1
    S["partner_epoch_old_fields"] = {"previously_unlabelled_rows": old_unl, "now_partner_epoch_asteroid_matches_by_src": dict(part_hits),
                                     "now_labelled_asteroid": int(part_hits.get(20, 0))}
    S["partner_epoch_all"] = {"asteroid_rows_from_partner_epoch": int((ast & (R["ast_side"] == "partner")).sum()),
                              "any_asteroid_match_partner_epoch": int(((R["ast_side"] == "partner")).sum())}
    # glitches
    gl = R["src"] == 50
    S["glitch_astexam8"] = {"rows": int(gl.sum()), "fields": int(len(set(R["field"][gl].tolist()))),
                            "frame_pairs": int(len(set(R["group"][gl].tolist()))),
                            "by_type": dict(Counter(R["glitch_type"][gl].tolist())), "by_rule": dict(Counter(R["glitch_rule"][gl].tolist())),
                            "by_conf": dict(Counter(R["glitch_conf"][gl].tolist())),
                            "high_conf_by_type": dict(Counter(R["glitch_type"][gl & (R["glitch_conf"] == "high")].tolist())),
                            "high_conf_fields": int(len(set(R["field"][gl & (R["glitch_conf"] == "high")].tolist()))),
                            "by_kind": {str(k): int(v) for k, v in Counter(R["kind"][gl].tolist()).items()},
                            "by_detector": {f"D{d}": int((gl & (R["detector"] == d)).sum()) for d in range(1, 7)}}
    elig = R["flux_epoch"] != -1
    br, nb = base_rates(files[::max(1, len(files) // 150)])
    exp = Counter()
    for k in R["kind"][elig]:
        for t, p in br.items():
            if t:
                exp[t] += (1 - (1 - p) ** 2) if k in (0, 3) else p
    obs = Counter(R["glitch_type"][gl & np.isin(R["glitch_rule"], ["a", "ab"])].tolist())
    S["glitch_rule_a_chance"] = {"eligible_rows": int(elig.sum()), "random_positions": nb,
                                 "base_rate_per_exposure": {k: round(v, 4) for k, v in br.items()},
                                 "observed_vs_chance": {t: [int(obs.get(t, 0)), round(exp.get(t, 0), 1),
                                                            round(max(0.0, 1 - exp.get(t, 0) / obs[t]), 2) if obs.get(t) else None]
                                                        for t in sorted(set(obs) | set(exp))}}
    # glitch8 (realexam7)
    G = defaultdict(list)
    for f in sorted(glob.glob(os.path.join(t5.HERE, "glitch8", "*.npz"))):
        z = np.load(f)
        n = len(z["y"])
        if n == 0:
            continue
        G["src"].append(z["src"]); G["gt"].append(z["glitch_type"]); G["gr"].append(z["glitch_rule"]); G["gc"].append(z["glitch_conf"])
        G["patch"].append(np.array([os.path.basename(f)[:-4]] * n))
    if G:
        G = {k: np.concatenate(v) for k, v in G.items()}
        g8 = G["src"] == 50
        S["glitch_realexam7"] = {"rows": int(len(G["src"])), "glitch_rows": int(g8.sum()), "patches_with_glitch": int(len(set(G["patch"][g8].tolist()))),
                                 "by_type": dict(Counter(G["gt"][g8].tolist())), "by_rule": dict(Counter(G["gr"][g8].tolist())),
                                 "by_patch": dict(Counter(G["patch"][g8].tolist()))}
        hc = gl & (R["glitch_conf"] == "high")
        S["glitch_total"] = {"high_conf_rows": int(hc.sum() + (g8 & (G["gc"] == "high")).sum()),
                             "high_conf_fields_or_patches": int(len(set(R["field"][hc].tolist())) + len(set(G["patch"][g8 & (G["gc"] == "high")].tolist()))),
                             "rows": int(gl.sum() + g8.sum()),
                             "fields_or_patches": int(len(set(R["field"][gl].tolist())) + len(set(G["patch"][g8].tolist())))}
    # sims
    sims = [f for f in glob.glob(os.path.join(t5.HERE, "sim8_single", "*.npz"))]
    sc = Counter(); sd = Counter(); sv = Counter(); inj = Counter(); nf = 0
    for f in sims:
        z = np.load(f)
        nf += 1
        for s_, d_, v_ in zip(z["src"], z["detector"], z["sim_variant"]):
            sc[int(s_)] += 1; sd[f"D{int(d_)}"] += 1; sv[str(v_)] += 1
        js = json.load(open(f[:-4] + "_inj.json"))
        for r in js:
            inj[(r["cls"])] += 1
    S["sim8_single"] = {"runs_with_rows": nf, "rows_by_src": {str(k): v for k, v in sorted(sc.items())},
                        "rows_by_class": {"asteroid(y=1)": sum(v for k, v in sc.items() if k % 2 == 0),
                                          "glitch(y=0)": sum(v for k, v in sc.items() if k % 2 == 1)},
                        "rows_by_detector": dict(sd), "rows_by_variant": dict(sv),
                        "injected_by_class": {"asteroid": inj.get(1, 0), "glitch": inj.get(0, 0)}}
    for name in ("adv5.json", "score5.json"):
        p = os.path.join(t5.LOGS, name)
        if os.path.exists(p):
            S[name[:-5]] = json.load(open(p))
    t5.jdump(S, os.path.join(t5.HERE, "summary.json"))
    print(json.dumps(S, indent=1)[:6000])


if __name__ == "__main__":
    main()
