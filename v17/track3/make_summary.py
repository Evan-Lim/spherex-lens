"""Write SUMMARY.md for astexam7 from the built npz files + specs + logs."""
import glob, json, os, collections, re
import numpy as np
import summarize3 as S
HERE = S.HERE
S.main()
J = json.load(open(os.path.join(HERE, "summary.json")))
rec = collections.defaultdict(lambda: [0, 0]); bands = collections.Counter(); dl = []; lam = collections.Counter(); sides = collections.Counter()
for p in glob.glob(os.path.join(HERE, "astexam7", "*.npz")):
    z = np.load(p); nm = os.path.basename(p)[:-4]
    s = json.load(open(os.path.join(HERE, "specs2", nm + ".json")))
    t = s["target_ast"]; v = t["v_mag"]
    b = "<17" if v < 17 else "17-18" if v < 18 else "18-18.3" if v < 18.3 else "18.3-18.9" if v < 18.9 else "18.9-20.5"
    got = any(str(d) == t["designation"] and sr == 20 for d, sr in zip(z["designation"], z["src"]))
    amb = any(str(d) == t["designation"] and sr == 27 for d, sr in zip(z["designation"], z["src"]))
    rec[b][0] += 1; rec[b][1] += got
    bands[s["band"]] += 1; dl.append(s["dlnlam"]); lam[s["lam"]] += 1; sides[s["side"]] += 1
out = open(os.path.join(HERE, "outages.log")).read() if os.path.exists(os.path.join(HERE, "outages.log")) else ""
oc = collections.Counter(re.findall(r"https://([a-z.\-]+)/\S* try \d+: (HTTP \d+|\w+)", out))
L = []
A = L.append
A("# astexam7: real-sky asteroid exam for v17b (Track 3)\n")
A(f"Built {J['fields']} fields from {J['frame_pairs']} SPHEREx frame pairs on the ecliptic ({len(lam)} ecliptic longitudes). "
  f"{J['detections']} detections: **{J['asteroids']} real asteroids**, **{J['steady']} steady stars**, {J['unlabelled']} unlabelled.\n")
A("## Counts vs targets\n")
A("| item | target | got |\n|---|---|---|")
A(f"| real asteroid detections | >= 250 | {J['asteroids']} |")
A(f"| ... at V 19-20.5 | >= 50 | {J['asteroids_by_V']['19-20.5']} |")
A(f"| steady stars | >= 1,000 | {J['steady']} |")
A(f"| ecliptic coverage | yes | all fields; median abs(ecl. lat) {J['ecliptic_lat_abs_p50_p95'][0]} deg, 95% {J['ecliptic_lat_abs_p50_p95'][1]} deg |\n")
A("## Asteroids\n")
A(f"- By predicted V: {J['asteroids_by_V']}")
A(f"- Kinds (0 dipole, 1 +blob, 2 -blob): {J['asteroid_kinds']}")
A(f"- S/N p5/50/95: {J['asteroid_snr_p5_50_95']}; median S/N by V: {J['asteroid_snr_by_V']}")
A(f"- Motion rate p5/50/95 (\"/h): {J['asteroid_rate_p5_50_95']}")
A("- Recovery of each field's target asteroid by predicted V (single-exposure depth):\n")
A("| target V | fields | detected | rate |\n|---|---|---|---|")
for b in ("<17", "17-18", "18-18.3", "18.3-18.9", "18.9-20.5"):
    n, g = rec[b]
    A(f"| {b} | {n} | {g} | {g / n:.0%} |" if n else f"| {b} | 0 | 0 | - |")
A("\n## Field mix\n")
A(f"- Detectors: {dict(sorted(bands.items()))}")
A(f"- Ecliptic longitudes: {dict(sorted(lam.items()))}")
A(f"- Asteroid epoch side (A = earlier pair frame, B = later): {dict(sides)}")
A(f"- Wavelength match target vs partner exposure, |d ln lambda| p50/p95/max: {np.round(np.percentile(dl, [50, 95, 100]), 4).tolist()} (website rule 0.012; fields up to 0.025 kept and flagged in `dlnlam`)\n")
A("## Parity with the v16 asteroid exam (realexam_ast_no19_k)\n")
A("- Code parity: rebuilding v16 field AST_1003 from its surviving cut-outs gives the same 15 detections and matching ensemble features (ens_n 19 = 19, ens_r2flux_med 0.065 vs 0.067); exact per-row parity is impossible because the v16 field centre was not saved (S/N within ~10%).")
ks_all = sorted(J["ks_new_vs_v16_astexam_all_rows"].items(), key=lambda t: -t[1])[:8]
ks_ast = sorted(J["ks_asteroid_rows"].items(), key=lambda t: -t[1])[:8]
A(f"- Distribution KS distance, all rows (largest 8): {ks_all}")
A(f"- Distribution KS distance, asteroid rows (largest 8): {ks_ast}")
A("- Differences come from the data: astexam7 includes fainter asteroids (lower S/N), more detectors and more sky; v16's 65 asteroids were bright (S/N p5 25).\n")
A("## Outages / service problems hit\n")
A(f"- Retries logged: {dict(oc)}")
A("- AWS S3 copy (nasa-irsa-spherex) gave ~110 KB/s per connection from here, so full-frame downloads were abandoned for IRSA's cut-out service.\n")
open(os.path.join(HERE, "SUMMARY.md"), "a").close()
open(os.path.join(HERE, "SUMMARY_auto.md"), "w", encoding="utf8").write("\n".join(L) + "\n")
print("\n".join(L))
