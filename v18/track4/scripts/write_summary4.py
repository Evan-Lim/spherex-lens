"""Compose track4/summary_raw.md (data tables only) from summary.json, summary_sig5.json, funnel.csv, visits_before_after.csv
(the narrative sections are in track4/summary_text.md, written by hand, and are prepended)."""
import csv, json, os
T4 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = json.load(open(os.path.join(T4, "summary.json")))
S5 = json.load(open(os.path.join(T4, "summary_sig5.json"))) if os.path.exists(os.path.join(T4, "summary_sig5.json")) else None
out = []
txt = os.path.join(T4, "summary_text.md")
if os.path.exists(txt):
    out.append(open(txt).read())
out.append("\n## Label counts (realexam8, sigma 6 = production threshold)\n")
out.append("| class | rows |\n|---|---|\n" + "\n".join(f"| {k} | {v} |" for k, v in S["totals"].items()))
out.append(f"\nunique changed_real stars: {S['changed_unique_stars']}; patches with >=1 changed_real: {S['patches_with_changed']}\n")
out.append("\n### changed_real by vclass (L3)\n\n| vclass | all | of which phase-targeted |\n|---|---|---|\n" +
           "\n".join(f"| {k} | {v} | {S['changed_by_vclass_phase_targeted'].get(k, 0)} |" for k, v in S["changed_by_vclass"].items()))
out.append("\n### Patches with >=5 changed_real rows\n\n| patch | rows | unique stars |\n|---|---|---|\n" +
           "\n".join(f"| {p} | {n} | {u} |" for p, n, u in S["patches_ge5_changed"]))
out.append("\n### Per patch\n\n| patch | rows | changed_real (uniq) | phase-targeted changed | steady | catalogued_quiet | grey_zone | none |\n|---|---|---|---|---|---|---|---|\n" +
           "\n".join(f"| {p} | {d['rows']} | {d['changed_real']} ({d['uniq_pos']}) | {d['phase_pos']} | {d['steady']} | {d['catalogued_quiet']} | {d['grey_zone']} | {d['none']} |"
                     for p, d in sorted(S["per_patch"].items())))
out.append("\n## Visits before / after (visits_before_after.csv)\n")
vb = list(csv.DictReader(open(os.path.join(T4, "visits_before_after.csv"))))
out.append("| patch | exposures before -> after (+QR3) | visits before (>=15 exp) | visits after (>=15 exp) | pairs used before -> after | phase runs | changed before -> after |\n|---|---|---|---|---|---|---|\n" +
           "\n".join(f"| {r['patch']} | {r['exposures_before']} -> {r['exposures_after']} (+{r['new_qr3_exposures']}) | {r['visits_before']} ({r['visits_before_ge15']}) | "
                     f"{r['visits_after']} ({r['visits_after_ge15']}) | {r['pairs_used_before']} -> {r['pairs_used_after']} | {r['phase_pairs_used']} | {r['changed_before']} -> {r['changed_after']} |" for r in vb))
t = S["visits_before_after_totals"]
out.append(f"\nTotals: visits {t['visits_before']} -> {t['visits_after']}; usable visit pairs {t['pairs_before']} -> {t['pairs_after']}; phase-targeted runs {t['phase_pairs']}.\n")
out.append("\n## Funnel (funnel.csv; catalogued star x run rows)\n")
F = list(csv.DictReader(open(os.path.join(T4, "funnel.csv"))))
cols = ["group", "rows", "measurable", "changed", "changed_detected", "detection_rate", "undet_S_below_thr", "undet_absS_ge5_lt_thr",
        "undet_S_above_thr_sign_disagree", "undet_det_within6to9", "undet_S_above_thr_no_det_within6"]
out.append("| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n" + "\n".join("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |" for r in F))
if S5:
    out.append("\n## Variant: detection threshold 5 sigma (realexam8_sig5, regular pairs only, 17 patches)\n")
    out.append("| class | rows |\n|---|---|\n" + "\n".join(f"| {k} | {v} |" for k, v in S5["totals"].items()))
    f5 = S5.get("funnel_all") or {}
    out.append(f"\nfunnel (regular pairs): changed {f5.get('changed')}, detected {f5.get('changed_detected')}, rate {f5.get('detection_rate')}\n")
out.append("\n## Parity of feature medians vs realexam7 (regular rows)\n")
for p, d in S["parity"].items():
    out.append(f"\n### {p}: realexam8 n={d['n_new']}, realexam7 n={d['n_old']}\n\n| feature | realexam8 | realexam7 |\n|---|---|---|\n" +
               "\n".join(f"| {k} | {a} | {b} |" for k, (a, b) in d["medians"].items()))
open(os.path.join(T4, "summary_raw.md"), "w").write("\n".join(out) + "\n")
print("written", sum(len(x) for x in out))
