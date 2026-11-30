import numpy as np, glob, os, json, joblib, collections, warnings; warnings.filterwarnings("ignore")
import sys; sys.path.insert(0, "C:/Users/User/spherex-ml/v17"); import v17a as V, score_ast7 as S
from sklearn.metrics import roc_auc_score
T2="C:/Users/User/spherex-ml/v17/track2/realexam7"; out={}
def load7(d, extra=()):
    P=[]
    for p in sorted(glob.glob(os.path.join(d,"*.npz"))):
        z=np.load(p,allow_pickle=True); n=len(z["y"])
        if n==0: continue
        q={k:z[k] for k in ("X","stamps","y","kind","src","extra","CF","COL")}
        for k in extra: q[k]=z[k] if z[k].shape[:1]==(n,) else np.array([z[k]]*n)
        q["field"]=np.array([os.path.basename(p)[:-4]]*n); P.append(q)
    return {k:np.concatenate([q[k] for q in P]) for k in P[0]}
M=joblib.load("models/v17a_noM2_final.joblib"); MV=joblib.load("models/v17b_noM2.joblib")
def sc(M,A):
    A=V.add_stamp_feats(A); F,names=V.block(A); return S.score(M,F,names), F, names
# --- 1. threshold question on REAL unlabelled detections
R7=load7(T2,("label4","gmag","star_id","provenance","vtype","fc_A","sig","dominance","n_visits"))
pa,F7,names=sc(M,dict(R7))
A7=load7("C:/Users/User/spherex-ml/v17/track3/astexam7",("vmag","group"))
pb,FA7,_=sc(M,dict(A7))
for name,p,lab,fld in [("realexam7 (41 non-ecliptic patches)",pa,R7["label4"],R7["field"]),("astexam7 (845 ecliptic fields)",pb,np.where(A7["y"]==1,"asteroid",np.where(A7["y"]==0,"steady","unlab")),A7["field"])]:
    for t in (0.5,0.17):
        f=p>=t; c=collections.Counter(lab[f])
        print(f"[thr] {name} thr={t}: flagged {f.sum()} of {len(p)} ({100*f.mean():.1f}%), per field {f.sum()/len(set(fld)):.2f}; by label {dict(c)}")
# --- 2. variable head: does colour / star type alone explain it? single-feature AUCs on realexam7 labelled
lab=R7["label4"]; m=np.isin(lab,["changed_real","steady","catalogued_quiet"]); y=(lab[m]=="changed_real").astype(int)
pv,_,_=sc(MV,dict(R7))
aucs=[]
for j,n in enumerate(names):
    v=F7[m,j]; ok=np.isfinite(v)
    if ok.sum()>50 and len(set(y[ok]))==2:
        a=roc_auc_score(y[ok],v[ok]); aucs.append((max(a,1-a),n,ok.mean()))
aucs.sort(reverse=True); print("[var] top single-feature AUCs (changed vs not):",[(n,round(a,3),round(c,2)) for a,n,c in aucs[:10]])
print("[var] gmag AUC:",round(roc_auc_score(y,np.nan_to_num(R7["gmag"][m],nan=20)),3)," dominance AUC:",round(roc_auc_score(y,np.nan_to_num(R7["dominance"][m])),3))
print("[var] catalogued_quiet vs steady separable by features? quiet n",(lab=="catalogued_quiet").sum())
mq=np.isin(lab,["steady","catalogued_quiet"]); yq=(lab[mq]=="catalogued_quiet").astype(int)
print("[var] variable-head score AUC quiet-vs-steady (should be ~0.5 if it judges change, not star type):",round(roc_auc_score(yq,pv[mq]),3))
print("[var] unique stars among changed_real:",len(set(R7["star_id"][lab=="changed_real"])), " per-patch:",dict(collections.Counter(R7["field"][lab=="changed_real"])))
print("[var] vtype of changed_real:",dict(collections.Counter(R7["vtype"][lab=="changed_real"])), " provenance:",dict(collections.Counter(R7["provenance"][lab=="changed_real"])))
print("[var] grey_zone with high variable-head score (>=0.5):",int((pv[lab=="grey_zone"]>=.5).sum()),"of",int((lab=="grey_zone").sum()), "; 'none' rows >=0.5:",int((pv[lab=="none"]>=.5).sum()),"of",int((lab=="none").sum()))
# --- 3. asteroid misses
ya=A7["y"]; vm=A7["vmag"]; snr=A7["X"][:,0]; kind=A7["kind"]
ast=ya==1; miss=ast&(pb<.5)
print("[ast] misses @0.5:",miss.sum(),"of",ast.sum(), " median snr hit/miss:",round(float(np.median(snr[ast&~miss])),1),round(float(np.median(snr[miss])),1), " kind of misses:",dict(collections.Counter(kind[miss].tolist())))
grp=A7["group"]; print("[ast] frame-pair groups:",len(set(grp))," asteroids per group max:",max(collections.Counter(grp[ast]).values()))
# --- 4. domain gap: sim vs each real exam
Ss=[V.load_dir(d) for d in V.SYN]; Sd={k:np.concatenate([q[k] for q in Ss]) for k in Ss[0]}
Sd=V.add_stamp_feats(Sd); FS,_=V.block(Sd)
import lightgbm as lgb
from sklearn.model_selection import GroupKFold
rng=np.random.default_rng(0)
for nm,FR,fr in [("realexam6p(v16)",None,None),("realexam7",F7,R7["field"]),("astexam7",FA7,A7["field"])]:
    if FR is None:
        R6=V.add_stamp_feats(V.load_dir("realexam6p_m",keep_unlabelled=True)); FR,_=V.block(R6); fr=R6["field"]
    s=rng.choice(len(FS),min(len(FS),3*len(FR),20000),replace=False)
    X=np.vstack([FS[s],FR]); yy=np.r_[np.zeros(len(s)),np.ones(len(FR))]; g=np.r_[Sd["field"][s],np.char.add("R_",fr.astype(str))]
    p=np.zeros(len(yy))
    for tr,te in GroupKFold(5).split(X,groups=g):
        p[te]=lgb.LGBMClassifier(verbose=-1,n_estimators=200,learning_rate=.05,num_leaves=15,n_jobs=6).fit(X[tr],yy[tr]).predict_proba(X[te])[:,1]
    print(f"[gap] sim vs {nm}: AUC {roc_auc_score(yy,p):.3f}")
# --- 5. missingness in new exams
for nm,A in [("realexam7",R7),("astexam7",A7)]:
    X=A["X"]; print(f"[miss] {nm}: fwhm NaN {np.isnan(X[:,2]).mean():.3f} noise NaN {np.isnan(X[:,13]).mean():.3f} COL0 NaN {np.isnan(A['COL'][:,0]).mean():.3f}; asteroid_match etc all-NaN: {[int(np.isnan(X[:,i]).all()) for i in (15,16,17,18,19,21)]}")
