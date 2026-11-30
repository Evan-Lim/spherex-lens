import numpy as np, glob, os, warnings; warnings.filterwarnings("ignore")
import sys; sys.path.insert(0,"C:/Users/User/spherex-ml/v17"); import v17a as V
import lightgbm as lgb
from sklearn.model_selection import GroupKFold
from sklearn.metrics import roc_auc_score
from sklearn.inspection import permutation_importance
P=[]
for p in sorted(glob.glob("C:/Users/User/spherex-ml/v17/track3/astexam7/*.npz")):
    z=np.load(p,allow_pickle=True)
    if len(z["y"])==0: continue
    P.append({k:z[k] for k in ("X","stamps","y","kind","src","extra","CF","COL")}|{"field":np.array([str(z["group"])]*len(z["y"]))})
A={k:np.concatenate([q[k] for q in P]) for k in P[0]}; A=V.add_stamp_feats(A); FA,names=V.block(A)
Ss=[V.load_dir(d) for d in V.SYN]; Sd={k:np.concatenate([q[k] for q in Ss]) for k in Ss[0]}; Sd=V.add_stamp_feats(Sd); FS,_=V.block(Sd)
rng=np.random.default_rng(0); s=rng.choice(len(FS),20000,replace=False)
X=np.vstack([FS[s],FA]); y=np.r_[np.zeros(len(s)),np.ones(len(FA))]; g=np.r_[Sd["field"][s],np.char.add("A_",A["field"].astype(str))]
def auc(cols,label):
    p=np.zeros(len(y))
    for tr,te in GroupKFold(5).split(X,groups=g):
        p[te]=lgb.LGBMClassifier(verbose=-1,n_estimators=200,learning_rate=.05,num_leaves=15,n_jobs=6).fit(X[tr][:,cols],y[tr]).predict_proba(X[te][:,cols])[:,1]
    print(f"[gap-ast] {label}: AUC {roc_auc_score(y,p):.3f}",flush=True)
allc=list(range(len(names))); auc(allc,"all features")
noecl=[i for i,n in enumerate(names) if n!="abs_ecl_lat_deg"]; auc(noecl,"without abs_ecl_lat_deg")
noctx=[i for i in noecl if not names[i].startswith(("ctx","col","miss_colour"))]; auc(noctx,"without ecl lat, field-context, colour")
m=lgb.LGBMClassifier(verbose=-1,n_estimators=200,learning_rate=.05,num_leaves=15,n_jobs=6).fit(X[:,noecl],y)
idx=rng.choice(len(y),8000,replace=False)
pi=permutation_importance(m,X[idx][:,noecl],y[idx],n_repeats=3,random_state=0,scoring="roc_auc")
o=np.argsort(-pi.importances_mean)[:8]; print("[gap-ast] top shift features (no ecl):",[(names[noecl[i]],round(pi.importances_mean[i],3)) for i in o])
