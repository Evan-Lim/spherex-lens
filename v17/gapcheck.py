import numpy as np, v17a as V, lightgbm as lgb
from sklearn.model_selection import GroupKFold
from sklearn.metrics import roc_auc_score
rng=np.random.default_rng(1)
Ss=[V.load_dir(d) for d in V.SYN]; Sd={k:np.concatenate([q[k] for q in Ss]) for k in Ss[0]}
keep=(Sd["y"]>=0)&~np.isin(Sd["src"],[2,9,4,5]); Sd={k:v[keep] for k,v in Sd.items()}
R=V.load_dir("realexam6p_m",keep_unlabelled=True)
A={k:np.concatenate([Sd[k],R[k]]) for k in Sd}; S=np.zeros(len(A["y"]),bool); S[:len(Sd["y"])]=True
A=V.add_stamp_feats(A)
def auc(F,w=None,label=""):
    si=np.where(S)[0]; ri=np.where(~S)[0]; s=rng.choice(si,12000,replace=False); idx=np.r_[s,ri]
    yd=(~S[idx]).astype(int); g=A["field"][idx]; p=np.zeros(len(idx))
    for tr,te in GroupKFold(5).split(idx,groups=g):
        m=lgb.LGBMClassifier(verbose=-1,n_estimators=200,learning_rate=.05,num_leaves=15,n_jobs=4).fit(F[idx][tr],yd[tr],sample_weight=None if w is None else w[idx][tr])
        p[te]=m.predict_proba(F[idx][te])[:,1]
    print(f"{label:40s} AUC={roc_auc_score(yd,p,sample_weight=None if w is None else w[idx]):.3f}",flush=True)
F0,_=V.block(dict(A)); auc(F0,label="v16 features + E4 indicators (no A5)")
A5=V.augment_a5(dict(A),S,np.random.default_rng(V.SEED)); F1,_=V.block(A5); auc(F1,label="after A5")
fields=np.unique(A5["field"]); w=V.domain_weights(F1,S,~S,fields,A5["field"])
auc(F1,w,label="after A5 + M2 weights (weighted AUC)")
