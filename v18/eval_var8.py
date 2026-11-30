import numpy as np, glob, collections, sys, json
from sklearn.metrics import roc_auc_score
T4="C:/Users/User/spherex-ml/v18/track4/realexam8"
K=["label4","fc_B","sig_B","vclass","star_uid","dominance","gmag"]; D={k:[] for k in K}; F=[]
for f in sorted(glob.glob(T4+"/*.npz")):
    z=np.load(f,allow_pickle=True)
    if len(z["y"])==0: continue
    for k in K: D[k]+=list(z[k])
    F+= [f.split("\\")[-1][:-4]]*len(z["y"])
D={k:np.array(v) for k,v in D.items()}; F=np.array(F)
def wil(k,n,z=1.96):
    p=k/n; c=(p+z*z/(2*n))/(1+z*z/n); h=z*np.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n); return f"[{100*(c-h):.0f}-{100*(c+h):.0f}]"
def report(tag, p_all, nreal):
    lab=D["label4"]; n=len(lab); p=p_all[-n:]
    pos=lab=="changed_real"; neg=np.isin(lab,["steady","catalogued_quiet"]); m=pos|neg; y=pos[m].astype(int)
    meas=(np.abs(D["fc_B"])>=0.07)&(D["sig_B"]>=2)
    print(f"== {tag}: AUC changed-vs-not {roc_auc_score(y,p[m]):.3f}")
    for name,h in [("ML @0.5",p>=.5),("measurement (half B)",meas),("ML OR measurement",(p>=.5)|meas),("ML AND measurement",(p>=.5)&meas)]:
        k,nn=int(h[pos].sum()),int(pos.sum()); fk,fn=int(h[neg].sum()),int(neg.sum())
        su=np.unique(D["star_uid"][pos]); ks=sum(h[pos & (D["star_uid"]==s)].any() for s in su)
        print(f"  {name:22s} rows {k}/{nn} = {100*k/nn:.1f}% {wil(k,nn)} | stars {ks}/{len(su)} | false alarms {fk}/{fn} = {100*fk/fn:.1f}% {wil(fk,fn)}")
    h=(p>=.5)|meas
    for vc in ["LPV","pulsator","eclipsing","eruptive"]:
        mm=pos&(D["vclass"]==vc)
        if mm.any(): print(f"  per class {vc:10s}: hybrid {int(h[mm].sum())}/{int(mm.sum())}, ML {int((p[mm]>=.5).sum())}/{int(mm.sum())}")
    q=np.isin(lab,["steady","catalogued_quiet"]); print(f"  shortcut check quiet-vs-steady AUC: {roc_auc_score((lab[q]=='catalogued_quiet').astype(int),p[q]):.3f} (want ~0.5)")
    print(f"  dominance AUC {roc_auc_score(y,np.nan_to_num(D['dominance'][m])):.3f}  gmag AUC {roc_auc_score(y,np.nan_to_num(D['gmag'][m],nan=20)):.3f}")
    blend=pos&(np.nan_to_num(D["dominance"])<0.5); print(f"  blended positives caught (hybrid): {int(h[blend].sum())}/{int(blend.sum())}; isolated {int(h[pos&~blend].sum())}/{int((pos&~blend).sum())}")
    lmc=np.char.startswith(F.astype(str),"LMC"); print(f"  LMC positives caught (hybrid) {int(h[pos&lmc].sum())}/{int((pos&lmc).sum())}; non-LMC {int(h[pos&~lmc].sum())}/{int((pos&~lmc).sum())}")
for tag in []:
    z=np.load(f"C:/Users/User/spherex-ml/v17/results/{tag}_oof.npz"); report(tag,z["judge_p"],None)

def fair(tag):
    z=np.load(f"C:/Users/User/spherex-ml/v17/results/{tag}_oof.npz"); lab=D["label4"]; n=len(lab); p=z["judge_p"][-n:]
    pos=lab=="changed_real"; neg=np.isin(lab,["steady","catalogued_quiet"]); g=D["gmag"].astype(float)
    lmc=np.char.startswith(F.astype(str),"LMC")
    print(f"== fairness checks {tag}")
    print(f"  negatives in LMC: {int((neg&lmc).sum())} of {int(neg.sum())}; positives in LMC {int((pos&lmc).sum())} of {int(pos.sum())}")
    print(f"  gmag median pos {np.nanmedian(g[pos]):.2f} vs neg {np.nanmedian(g[neg]):.2f}")
    for lo,hi in [(0,14),(14,15.5),(15.5,17),(17,25)]:
        b=(g>=lo)&(g<hi); pp=pos&b; nn=neg&b
        if pp.sum()>=3 and nn.sum()>=3:
            yy=np.r_[np.ones(pp.sum()),np.zeros(nn.sum())]; print(f"  G {lo}-{hi}: pos {int(pp.sum())} neg {int(nn.sum())} AUC {roc_auc_score(yy,np.r_[p[pp],p[nn]]):.3f}  FA@0.5 {int((p[nn]>=.5).sum())}/{int(nn.sum())}")
        else: print(f"  G {lo}-{hi}: pos {int(pp.sum())} neg {int(nn.sum())} (too few)")
    m=(pos|neg)&lmc
    if (neg&lmc).sum()>=3: print(f"  within-LMC AUC {roc_auc_score(pos[m].astype(int),p[m]):.3f}")
    # matched-brightness score: does the measured change predict as well as ML when brightness is fixed?
    yy=pos[pos|neg].astype(int); meas=np.abs(np.nan_to_num(D['fc_B'][pos|neg]))
    print(f"  |fc_B| alone AUC {roc_auc_score(yy,meas):.3f}; ML AUC {roc_auc_score(yy,p[pos|neg]):.3f}")
fair("v18_var")
