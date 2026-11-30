import glob, os, sys, json, numpy as np
M = sys.argv[1]
FN = ("snr","snr_minus","fwhm_ratio","ellipticity","psf_chi2","dipole_symmetry","dipole_sep_px","kind_dipole","kind_monopole",
      "kind_monopole_negative","bright_star_dist_arcsec","bright_star_gmag","masked_frac","noise_ratio","exposure_quality","n_pairs_seen",
      "colour_cross_detector","spec_ch4","spec_h2o","spec_nir_slope","abs_ecl_lat_deg","asteroid_match")
def load(d):
    P=[]
    for p in sorted(glob.glob(os.path.join(M,d,"*.npz"))):
        z=np.load(p); n=len(z["y"])
        P.append({k:z[k] for k in z.files} | {"field":np.array([os.path.basename(p)[:-4]]*n)})
    return {k:np.concatenate([q[k] for q in P]) for k in P[0]}
sets = {d: load(d) for d in ["data_m","data_cross_m","data_star_m","data_star2_m","data_ast_m","data_fm2_m","realexam6p_m","realexam6_m","realexam_ast_no19_k"]}
print("=== SET OVERVIEW")
for d,A in sets.items():
    y=A["y"]; u,c=np.unique(A["src"],return_counts=True)
    print(f"{d:22s} rows={len(y):6d} fields={len(set(A['field'])):3d} y=1:{(y==1).sum():6d} y=0:{(y==0).sum():6d} y<0:{(y<0).sum():6d}  src={dict(zip(u.tolist(),c.tolist()))}")
print("\n=== MISSING / NON-FINITE per feature block (fraction of rows)")
for d,A in sets.items():
    m={}
    for blk in ["X","CF","COL"]:
        nf=~np.isfinite(A[blk]); m[blk]=np.round(nf.mean(0),3).tolist()
    st=A["stamps"].astype(np.float32); m["stamp_nonfinite_rows"]=float((~np.isfinite(st)).any((1,2,3)).mean())
    m["stamp_allzero_any_plane"]=float((np.abs(st).reshape(len(st),4,-1).max(2)==0).any(1).mean())
    m["stamp_float16_sat"]=float((np.abs(st)>=65000).any((1,2,3)).mean())
    print(d, json.dumps(m))
print("\n=== CONSTANT / NEAR-CONSTANT X features (std==0) per set")
for d,A in sets.items():
    X=A["X"]; s=np.nanstd(np.where(np.isfinite(X),X,np.nan),0)
    print(d, [FN[i] for i in np.where(~(s>0))[0]])
print("\n=== EXACT DUPLICATES (X rows) within and across sets")
allX=[];tags=[]
for d,A in sets.items():
    Xr=np.round(A["X"],5); _,inv,cnt=np.unique(Xr,axis=0,return_inverse=True,return_counts=True)
    dup=(cnt[inv]>1).sum(); print(f"{d:22s} rows in duplicate groups: {dup}")
    allX.append(Xr); tags+= [d]*len(Xr)
