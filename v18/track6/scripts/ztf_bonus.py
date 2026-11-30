"""Bonus (not requested): ZTF alert photometry via the anonymous ALeRCE TAP for realexam7 labelled stars, to test whether
an existing public alert stream gives contemporaneous optical changes (same question as Task A, other survey)."""
import sys, json, numpy as np, pandas as pd, pyvo
sys.path.insert(0, 'C:/Users/User/spherex-ml/v18/track6/scripts')
from load_labels import labels, visits
T6 = 'C:/Users/User/spherex-ml/v18/track6'
tap = pyvo.dal.TAPService('https://tap.alerce.online/tap')
L = labels(); L = L[L.label4.isin(['changed_real', 'steady', 'catalogued_quiet'])].copy()
U = L.drop_duplicates(['patch', 'star_id', 'ra', 'dec'])
U = U[U.dec > -32]   # ZTF southern limit


def q(s):
    t = tap.run_sync(s, timeout=300).to_table()
    return t.to_pandas()


det = []
objs = []
for _, s in U.iterrows():
    o = q(f"SELECT oid, meanra, meandec, n_det, firstmjd, lastmjd FROM alerce_tap.object WHERE sid=0 AND "
          f"1=CONTAINS(POINT('ICRS',meanra,meandec),CIRCLE('ICRS',{s.ra},{s.dec},{3/3600}))")
    if len(o) == 0:
        continue
    o['patch'] = s.patch; o['star_id'] = s.star_id; o['ra_lab'] = s.ra; o['dec_lab'] = s.dec
    objs.append(o)
    ids = ','.join(f"'{x}'" if isinstance(x, str) else str(int(x)) for x in o.oid)
    for kind, sql in [('det', f"SELECT d.oid, d.mjd, d.band, z.magpsf, z.sigmapsf, z.magpsf_corr, z.sigmapsf_corr, z.isdiffpos, z.corrected "
                               f"FROM alerce_tap.detection AS d JOIN alerce_tap.ztf_detection AS z ON d.oid=z.oid AND d.measurement_id=z.measurement_id "
                               f"WHERE d.oid IN ({ids}) AND d.mjd > 60700"),
                      ('fp', f"SELECT d.oid, d.mjd, d.band, z.mag, z.e_mag, z.mag_corr, z.e_mag_corr, z.isdiffpos, z.corrected "
                              f"FROM alerce_tap.forced_photometry AS d JOIN alerce_tap.ztf_forced_photometry AS z ON d.oid=z.oid AND d.measurement_id=z.measurement_id "
                              f"WHERE d.oid IN ({ids}) AND d.mjd > 60700")]:
        try:
            dd = q(sql)
        except Exception as e:
            print('ERR', kind, s.patch, s.star_id, str(e)[:150], flush=True); continue
        if len(dd):
            dd['kind'] = kind; dd['patch'] = s.patch; dd['star_id'] = s.star_id
            det.append(dd)
    print(s.patch, s.star_id, s.label4, 'ztf objs', len(o), flush=True)
O = pd.concat(objs) if objs else pd.DataFrame()
D = pd.concat(det) if det else pd.DataFrame()
O.to_csv(f'{T6}/rubin/ztf_objects.csv', index=False); D.to_csv(f'{T6}/rubin/ztf_photometry_2025on.csv', index=False)
rows = []
for _, s in L.iterrows():
    ra0, de0, t, V = visits(s.patch)
    a, b = [int(x) for x in s.pair.split('-')]
    d = D[(D.patch == s.patch) & (D.star_id == s.star_id)] if len(D) else D
    rec = dict(patch=s.patch, row=s.row, star_id=s.star_id, label4=s.label4, gmag=s.gmag, vtype=s.vtype, pair=s.pair, fc_A=s.fc_A, fc_B=s.fc_B,
               ztf_found=len(d) > 0)
    for band in ('g', 'r'):
        for kind, mcol in (('fp', 'mag_corr'), ('det', 'magpsf_corr')):
            if not len(d):
                continue
            x = d[(d.kind == kind) & (d.band.astype(str).isin([band, {'g': '1', 'r': '2'}[band]])) & np.isfinite(d[mcol])]
            meds = []
            for vi in (a, b):
                t0, t1 = V[vi][0], V[vi][1]
                w = x[(x.mjd >= t0 - 10) & (x.mjd <= t1 + 10)]
                meds.append((np.median(w[mcol]) if len(w) else np.nan, len(w)))
            rec[f'{kind}_{band}_n_a'] = meds[0][1]; rec[f'{kind}_{band}_n_b'] = meds[1][1]
            rec[f'{kind}_{band}_dmag'] = meds[1][0] - meds[0][0]
    rows.append(rec)
R = pd.DataFrame(rows)
R.to_csv(f'{T6}/rubin/ztf_label_check.csv', index=False, float_format='%.5g')
print(R.groupby('label4').ztf_found.sum())
cols = [c for c in R.columns if c.endswith('_dmag')]
R['ztf_contemp'] = R[cols].notna().any(axis=1)
print('rows with contemporaneous ZTF dmag (+-10 d of both visits):', R.ztf_contemp.sum())
print(R[R.ztf_contemp][['patch', 'star_id', 'label4', 'gmag', 'vtype', 'pair', 'fc_A'] + cols].to_string())
