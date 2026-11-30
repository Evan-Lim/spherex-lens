import numpy as np, glob, json, os, collections, warnings; warnings.filterwarnings("ignore")
from sklearn.metrics import roc_auc_score
T5="C:/Users/User/spherex-ml/v18/track5"
z=np.load("ast_head_oof.npz",allow_pickle=True); src=z["src"]; hi=z["hi"]; fld=z["field"]; p=z["v18_real+sim+unlneg"]; g=z["grp"]
thr=json.load(open("v18_thresholds.json"))["asteroid_head_thresholds"]
ast=src==20; unl=(src==25)|((src==50)&~hi); pub=p>=thr["public_0.25_per_field"]; rev=(p>=thr["review_1.7_per_field"])&~pub
# per-field context from astexam8
nast={}; kinds=[]; X=[]; gtype=[]; det=[]; ecl=[]
for f in sorted(glob.glob(T5+"/astexam8/*.npz")):
    q=np.load(f,allow_pickle=True)
    if len(q["y"])==0: continue
    nast[os.path.basename(f)[:-4]]=int(np.sum(q["n_ast_in_field"])); kinds+=list(q["kind"]); X.append(q["X"]); gtype+=list(q["glitch_type"]); det+=list(q["detector"])
X=np.vstack(X); kinds=np.array(kinds); gtype=np.array(gtype); det=np.array(det)
assert len(X)==len(p)
na=np.array([nast[f] for f in fld])
print("[Q3 unexplained] public flags: asteroids",int((pub&ast).sum()),"unexplained",int((pub&unl).sum()),"(share asteroid",round((pub&ast).sum()/max(1,(pub&(ast|unl)).sum()),3),")")
# do unexplained public flags track known-asteroid density (=> likely unknown asteroids) ?
for lo,hi_ in [(0,3),(3,8),(8,20),(20,999)]:
    m=(na>=lo)&(na<hi_); fl=np.unique(fld[m])
    print(f"  fields with {lo}-{hi_} known asteroids: {len(fl)} fields | unexplained public flags/field {((pub&unl&m).sum()/max(1,len(fl))):.3f} | asteroid flags/field {((pub&ast&m).sum()/max(1,len(fl))):.3f}")
print("  kind of unexplained public flags:",dict(collections.Counter(kinds[pub&unl].tolist())),"| asteroids:",dict(collections.Counter(kinds[pub&ast].tolist())))
print("  low-confidence glitch type among unexplained public:",dict(collections.Counter(gtype[pub&unl].tolist())))
print("  detector of unexplained public:",dict(collections.Counter(det[pub&unl].tolist())))
print("  snr median unexplained-public vs asteroid-public:",round(float(np.median(X[pub&unl,0])),1),round(float(np.median(X[pub&ast,0])),1))
# leakage: same asteroid designation in several validation groups?
des=[]
for f in sorted(glob.glob(T5+"/astexam8/*.npz")):
    q=np.load(f,allow_pickle=True)
    if len(q["y"]): des+=list(q["designation"])
des=np.array(des); m=ast
grp_by=collections.defaultdict(set)
for d,gg in zip(des[m],g[m]): grp_by[d].add(gg)
multi=[d for d,s in grp_by.items() if len(s)>1]
print("[leak] asteroid objects:",len(grp_by),"| objects appearing in >1 validation group:",len(multi),"| their detections:",int(np.isin(des[m],multi).sum()))
# shortcut scan: single-feature AUC asteroid vs unexplained (the realistic negatives)
FN=("snr","snr_minus","fwhm_ratio","ellipticity","psf_chi2","dipole_symmetry","dipole_sep_px","kind_dipole","kind_monopole","kind_monopole_negative","bright_star_dist_arcsec","bright_star_gmag","masked_frac","noise_ratio","exposure_quality","n_pairs_seen","colour_cross_detector","spec_ch4","spec_h2o","spec_nir_slope","abs_ecl_lat_deg","asteroid_match")
mm=ast|unl; yy=ast[mm].astype(int); out=[]
for j,n in enumerate(FN):
    v=X[mm,j]; ok=np.isfinite(v)
    if ok.sum()>100 and len(set(yy[ok]))==2:
        a=roc_auc_score(yy[ok],v[ok]); out.append((round(max(a,1-a),3),n,round(float(ok.mean()),2)))
    miss=(~np.isfinite(v)).astype(float)
    if 0.01<miss.mean()<0.99: out.append((round(max(roc_auc_score(yy,miss),1-roc_auc_score(yy,miss)),3),"MISSING_"+n,1.0))
print("[shortcut] top single-feature AUCs asteroid vs unexplained:",sorted(out,reverse=True)[:8])
print("[review band] per field:",round(float((rev&unl).sum())/len(np.unique(fld)),2),"unexplained;",int((rev&ast).sum()),"asteroids")
