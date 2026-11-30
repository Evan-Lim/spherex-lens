import sys, numpy as np, collections
sys.argv=[sys.argv[0]]+sys.argv[1:]
import build_patch as B
from astropy.io import fits
from astropy.wcs import WCS
patch=sys.argv[1]
J, ex = B.load_meta(patch)
for e in ex:
    with fits.open(e["path"]) as h: w=WCS(h["IMAGE"].header)
    e["lc"]=float(B.lnlam_at(e,w,[J["ra"]],[J["dec"]])[0][0])
nv=1+max(e["visit"] for e in ex)
for v in range(nv):
    E=[e for e in ex if e["visit"]==v]
    print("visit",v,"n",len(E),"mjd %.1f-%.1f"%(min(e["mjd"] for e in E),max(e["mjd"] for e in E)), "per det",dict(collections.Counter(e["det"] for e in E)))
    for d in range(1,7):
        l=sorted(np.exp([e["lc"] for e in E if e["det"]==d]))
        print("   D%d lam:"%d, np.round(l,3)[:40])
