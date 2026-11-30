import glob, os, sys, numpy as np, warnings; warnings.filterwarnings("ignore")
from sklearn.ensemble import HistGradientBoostingClassifier as H
from sklearn.model_selection import GroupKFold, cross_val_predict
from sklearn.metrics import roc_auc_score
M=sys.argv[1]
FN=("snr","snr_minus","fwhm_ratio","ellipticity","psf_chi2","dipole_symmetry","dipole_sep_px","kind_dipole","kind_monopole","kind_monopole_negative","bright_star_dist_arcsec","bright_star_gmag","masked_frac","noise_ratio","exposure_quality","n_pairs_seen","colour_cross_detector","spec_ch4","spec_h2o","spec_nir_slope","abs_ecl_lat_deg","asteroid_match")
CFN=[f"ctx{i}" for i in range(10)]; COLN=[f"col{i}" for i in range(9)]
NAMES=list(FN)+CFN+COLN
def load(d):
    P=[]
    for p in sorted(glob.glob(os.path.join(M,d,"*.npz"))):
        z=np.load(p); n=len(z["y"]); P.append({k:z[k] for k in ["X","CF","COL","y","src","extra","inj_snr"]}|{"field":np.array([os.path.basename(p)[:-4]]*n)})
    return {k:np.concatenate([q[k] for q in P]) for k in P[0]}
SYN=["data_m","data_cross_m","data_star_m","data_star2_m","data_ast_m","data_fm2_m"]
S=[load(d)|{} for d in SYN]
for d,a in zip(SYN,S): a["set"]=np.array([d]*len(a["y"]))
S={k:np.concatenate([a[k] for a in S]) for k in S[0]}
keep=(S["y"]>=0)&~np.isin(S["src"],[2,9,4,5]); S={k:v[keep] for k,v in S.items()}
R=load("realexam6p_m"); A6=load("realexam_ast_no19_k")
DEAD=[15,16,17,18,19,21]
LIVE=[i for i in range(41) if i not in DEAD]
NAMES=[NAMES[i] for i in LIVE]
def X(a): return np.column_stack([a["X"],a["CF"],a["COL"]]).astype(np.float32)[:,LIVE]
fs=lambda a:set(a["field"])
print("fields sim:",len(fs(S))," real exam:",len(fs(R))," overlap:",len(fs(S)&fs(R)), " real-only:",sorted(fs(R)-fs(S)))
# 1 adversarial validation: sim vs real sky (labelled real rows)
Rl={k:v[R["y"]>=0] for k,v in R.items()}
rng=np.random.default_rng(0); si=rng.choice(len(S["y"]),8000,replace=False)
Xa=np.vstack([X(S)[si],X(Rl)]); ya=np.r_[np.zeros(len(si)),np.ones(len(Rl["y"]))]; ga=np.r_[S["field"][si],Rl["field"]]
p=cross_val_predict(H(max_iter=200),Xa,ya,groups=ga,cv=GroupKFold(5),method="predict_proba")[:,1]
print("\nADVERSARIAL sim-vs-real AUC:",round(roc_auc_score(ya,p),3))
m=H(max_iter=200).fit(Xa,ya)
from sklearn.inspection import permutation_importance
pi=permutation_importance(m,Xa,ya,n_repeats=3,random_state=0,scoring="roc_auc")
o=np.argsort(-pi.importances_mean)[:8]; print(" top shift features:",[(NAMES[i],round(pi.importances_mean[i],3)) for i in o])
# missingness alone as a domain signal
Mi=~np.isfinite(Xa); Mi=Mi[:,Mi.std(0)>0]; p2=cross_val_predict(H(max_iter=100),Mi.astype(np.float32),ya,groups=ga,cv=GroupKFold(5),method="predict_proba")[:,1]
print(" AUC from missing-value pattern ONLY:",round(roc_auc_score(ya,p2),3))
# 2 shortcut test: can generator set be predicted (sets are single-label)
ys=np.unique(S["set"],return_inverse=True)[1]; si2=rng.choice(len(ys),12000,replace=False)
pp=cross_val_predict(H(max_iter=150),X(S)[si2],ys[si2],groups=S["field"][si2],cv=GroupKFold(5))
print("\nGENERATOR-ID accuracy from features (6 sets, chance~%.2f): %.3f"%(np.bincount(ys[si2]).max()/len(si2),(pp==ys[si2]).mean()))
# label purity per generator
for d in SYN:
    m_=S["set"]==d; print(f"  {d:14s} n={m_.sum():6d} positive share={S['y'][m_].mean():.2f}")
# 3 real exam label anatomy
print("\nREAL EXAM (probable key): per-field labelled positives / steady / unlabelled")
for f in sorted(fs(R)):
    m_=R["field"]==f; print(f"  {f:22s} var={(R['y'][m_]==1).sum():3d} steady={(R['y'][m_]==0).sum():3d} unl={(R['y'][m_]<0).sum():4d}")
print("positives concentrated: top3 fields hold", end=" ")
c=sorted([(R["y"][R["field"]==f]==1).sum() for f in fs(R)],reverse=True); print(sum(c[:3]),"of",sum(c), "; fields with 0 positives:",sum(1 for x in c if x==0))
# extra column semantics
for nm,a in [("real",R),("ast",A6)]:
    for code in np.unique(a["src"]):
        e=a["extra"][a["src"]==code]; e=e[np.isfinite(e)]
        if len(e): print(f"  extra[{nm} src={code}] n={len(e)} pct5/50/95=",np.round(np.percentile(e,[5,50,95]),3))
# 4 SNR / brightness coverage: sim positives vs real positives
for nm,a,msk in [("sim pos",S,S["y"]==1),("sim neg",S,S["y"]==0),("real var",R,R["y"]==1),("real steady",R,R["y"]==0),("real unlab",R,R["y"]<0),("ast real",A6,A6["src"]==20)]:
    s=a["X"][msk,0]; print(f"  snr {nm:12s} n={msk.sum():6d} p5/50/95={np.round(np.nanpercentile(s,[5,50,95]),1)}  dipole share={a['X'][msk,7].mean():.2f}")
