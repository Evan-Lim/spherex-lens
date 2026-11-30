import os, numpy as np, common as C, v15 as v12
A = v12.load(); R = A["is_real_sky"]; y = A["y"]; tag = os.environ["V12TAG"]
p = np.load(f"results/{tag}/v15_wr3000_wg2_wo1_l7_n300_cnn_s5.npy"); z = np.load(f"results/{tag}/stage1.npz")
fn = list(C.FEATURE_NAMES); snr = A["X"][:, fn.index("snr")]
print("field            src p_final trees cnn  snr  frac_c alpha_z r2flux kind")
for i in np.where(R & (y == 1))[0]:
    print(f"z={A['COL'][i,8]:+5.1f} dom={A['COL'][i,3]:.2f} {A['field'][i]:16s} {A['src'][i]} {p[i]:.2f} {z['p_out_g'][i]:.2f} {z['p_out_c'][i]:.2f} {snr[i]:6.1f} {A['extra'][i]:+.2f} {A['CF'][i,3]:+6.2f} {A['P2'][i,4]:.2f} {A['kind'][i]}")
st = R & (y == 0)
print("steady: n", st.sum(), "FA", (p[st] >= .5).mean(), " median alpha_z", np.median(np.abs(A['CF'][st,3])), "frac |alpha_z|>2", np.mean(np.abs(A['CF'][st,3])>2))
