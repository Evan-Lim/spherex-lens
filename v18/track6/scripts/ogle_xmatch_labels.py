"""Task B2(iv): cross-match realexam7 labelled rows with the full OGLE catalogue (2 arcsec)."""
import sys, numpy as np, pandas as pd
from astropy.coordinates import SkyCoord
import astropy.units as u
sys.path.insert(0, 'C:/Users/User/spherex-ml/v18/track6/scripts')
from load_labels import labels
from make_type_map import map_type
T6 = 'C:/Users/User/spherex-ml/v18/track6'
L = labels()
C = pd.read_csv(f'{T6}/ogle/ogle_catalogue.csv.gz', low_memory=False)
# prefer OGLE-IV row for duplicated IDs
C = C.sort_values('survey', ascending=False).drop_duplicates('ident')
cl = SkyCoord(L.ra.values * u.deg, L.dec.values * u.deg)
cc = SkyCoord(C.ra.values * u.deg, C.dec.values * u.deg)
idx, sep, _ = cl.match_to_catalog_sky(cc)
L['ogle_sep_arcsec'] = sep.arcsec
RMATCH = float(sys.argv[1]) if len(sys.argv) > 1 else 2.0
m = L.ogle_sep_arcsec < RMATCH
for c in ['ident', 'survey', 'field', 'catalog', 'ogle_type', 'I_mean', 'V_mean', 'period', 'I_amp', 'epoch']:
    L['ogle_' + c] = np.where(m, C[c].values[idx], np.nan if C[c].dtype.kind == 'f' else '')
# second-nearest within 2" (blend check)
idx2, sep2, _ = cl.match_to_catalog_sky(cc, nthneighbor=2)
L['ogle_n_within2'] = (sep.arcsec < 2).astype(int) + (sep2.arcsec < 2).astype(int)
L['vsx_class'] = L.vtype.map(lambda x: map_type(x, 'VSX'))
tm = pd.read_csv(f'{T6}/type_map.csv'); tmo = dict(zip(tm[tm.source == 'OGLE'].code, tm[tm.source == 'OGLE'].unified_class))
L['ogle_class'] = L.ogle_ogle_type.map(lambda t: tmo.get(t, ('eclipsing' if str(t).startswith('ECL') else ('pulsator' if str(t).startswith(('DCEP', 'ACEP')) else ''))) if t else '')
lab = L[L.label4.isin(['changed_real', 'steady', 'catalogued_quiet'])].copy()
cols = ['patch', 'row', 'label4', 'star_id', 'ra', 'dec', 'gmag', 'vtype', 'vsx_class', 'vamp', 'pair', 'fc_A', 'fc_B', 'ogle_sep_arcsec', 'ogle_n_within2',
        'ogle_ident', 'ogle_survey', 'ogle_catalog', 'ogle_ogle_type', 'ogle_class', 'ogle_I_mean', 'ogle_I_amp', 'ogle_period', 'ogle_epoch']
lab['match_radius_arcsec'] = RMATCH
lab[cols + ['match_radius_arcsec']].to_csv(f'{T6}/ogle_realexam7_xmatch' + ('' if RMATCH == 2.0 else f'_r{int(RMATCH)}') + '.csv', index=False, float_format='%.6g')
print('labelled rows', len(lab), 'with OGLE match <2"', (lab.ogle_sep_arcsec < RMATCH).sum())
print(pd.crosstab(lab.label4, lab.ogle_sep_arcsec < RMATCH))
ch = lab[lab.label4 == 'changed_real']
print('changed_real rows', len(ch), 'unique stars', ch.drop_duplicates(['patch', 'star_id']).shape[0])
print(ch[['patch', 'star_id', 'vtype', 'vsx_class', 'gmag', 'ogle_sep_arcsec', 'ogle_ogle_type', 'ogle_I_mean', 'ogle_I_amp', 'ogle_period']].to_string())
print('changed_real VSX class counts (rows):', ch.vsx_class.value_counts().to_dict())
print('changed_real OGLE type counts (rows):', ch.ogle_ogle_type.replace('', 'no_match').value_counts().to_dict())
in_ogle_patch = lab.patch.isin(['Baades_Window', 'Bulge_East', 'Bulge_North', 'Bulge_Plaut', 'Bulge_South', 'Bulge_West', 'LMC_Bar_E', 'LMC_Bar_W',
                                'LMC_North', 'LMC_South', 'SMC_Bar', 'SMC_Wing'])
print('labelled rows in OGLE target patches', in_ogle_patch.sum(), 'matched', (lab[in_ogle_patch].ogle_sep_arcsec < RMATCH).sum())
print(pd.crosstab(lab[lab.ogle_sep_arcsec < RMATCH].label4, lab[lab.ogle_sep_arcsec < RMATCH].ogle_ogle_type))
