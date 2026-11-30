import json, os, sys
import t3common as T
from t3common import np
import plan3, select3
pid = sys.argv[1]
pairs = {p["id"]: p for p in json.load(open("plan/framepairs.json"))}
p = pairs[pid]; AB = json.load(open(f"plan/ast_{pid}.json"))
A, B = p["A"], p["B"]
ras = np.array([q["ra"] for q in AB["A"]]); decs = np.array([q["dec"] for q in AB["A"]])
ok = plan3.inside(A["poly"], ras, decs, A["ra"], A["dec"], 0.15) & plan3.inside(B["poly"], ras, decs, A["ra"], A["dec"], 0.15)
cands = [dict(q, pair=pid) for q, o in zip(AB["A"], ok) if o and q.get("v_mag") is not None and q["v_mag"] <= 20.5]
print(len(cands), "cands")
print(select3.do_pair(p, cands))
