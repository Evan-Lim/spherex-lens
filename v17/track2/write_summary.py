"""Assemble SUMMARY.md from summarize.py, startable_funnel.py and fp_check.py outputs + catalogue counts."""
import glob, json, os, subprocess, sys, collections
HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
run = lambda *a, env=None: subprocess.run([PY, *a], cwd=HERE, capture_output=True, text=True, env=env).stdout
summ = run("summarize.py")
funnel = run("startable_funnel.py")
fp = open(os.path.join(HERE, "fp_check_final.txt")).read() if os.path.exists(os.path.join(HERE, "fp_check_final.txt")) else "(not run)"
cat = collections.Counter(); st = collections.Counter()
for f in glob.glob(os.path.join(HERE, "catalogs", "*.json")):
    J = json.load(open(f))
    for k in ("vsx", "asassn", "gvari", "wvar"):
        cat[k] += len(J.get(k) or [])
        st[(k, str(J["status"].get(k))[:6])] += 1
    for k, v in (J.get("repo") or {}).items():
        cat["repo_" + k] += len(v)
zp = collections.Counter(); drops = collections.Counter()
for f in glob.glob(os.path.join(HERE, "logs", "*.json")):
    for P in json.load(open(f)).get("pairs", []):
        if "dropped" in P:
            drops[P["dropped"].split(" (")[0]] += 1
        else:
            zp[P.get("zp_mode", "?").split(" (")[0]] += 1
head = open(os.path.join(HERE, "SUMMARY_head.md")).read()
with open(os.path.join(HERE, "SUMMARY.md"), "w") as f:
    f.write(head)
    f.write("\n\n## Catalogue rows fetched (8' around each of 42 patch centres; cached in catalogs/)\n\n")
    f.write(", ".join(f"{k} {v}" for k, v in sorted(cat.items())) + "\n\nQuery status counts: " + ", ".join(f"{a}:{b} x{n}" for (a, b), n in sorted(st.items())) + "\n")
    f.write("\n## Visit pairs\n\nUsed pairs by zero-point mode: " + json.dumps(dict(zp)) + "; dropped: " + json.dumps(dict(drops)) + "\n")
    f.write("\n## Catalogue-level funnel (every catalogued variable x used visit pair, detected or not)\n\n```\n" + funnel + "```\n")
    f.write("\n## False-change check on ORDINARY stars (fp_check.py, final noise model)\n\n```\n" + fp + "\n```\n")
    f.write("\n" + summ)
print(open(os.path.join(HERE, "SUMMARY.md")).read()[:3000])
