"""Build track6/rubin_crossmatch.csv from rubin_raw.json (per labelled row)."""
import sys, json, numpy as np, pandas as pd
sys.path.insert(0, 'C:/Users/User/spherex-ml/v18/track6/scripts')
from load_labels import labels, visits
T6 = 'C:/Users/User/spherex-ml/v18/track6'
raw = json.load(open(f'{T6}/rubin/rubin_raw.json'))
scan = json.load(open(f'{T6}/rubin/fink_patch_scan.json'))
ascan = json.load(open(f'{T6}/rubin/alerce_patch_scan.json'))
L = labels(); L = L[L.label4.isin(['changed_real', 'steady', 'catalogued_quiet'])].copy()


def lsst_antares(x):
    s = x.get('survey') or {}
    if isinstance(s, str):
        return False
    return bool((s.get('lsst') or {}).get('dia_object_id'))


rows = []
for _, s in L.iterrows():
    key = f"{s.patch}|{s.star_id}|{float(s.ra):.5f}|{float(s.dec):.5f}"
    r = raw.get(key, {})
    fk = r.get('fink') or []; al = r.get('alerce') or []; an = r.get('antares') or []; src = r.get('sources') or []
    an_l = [x for x in an if lsst_antares(x)]; an_z = [x for x in an if x.get('ztf') or (isinstance(x.get('survey'), dict) and 'ztf' in x['survey'])]
    ra0, de0, t, V = visits(s.patch)
    # Rubin alerts anywhere in the patch (600" Fink scan) -> nearest to the star and their time span
    pa = scan.get(s.patch, {}).get('result') or []
    if isinstance(pa, list) and pa:
        pra = np.array([x['r:ra'] for x in pa]); pde = np.array([x['r:dec'] for x in pa]); pt = np.array([x['r:midpointMjdTai'] for x in pa])
        sep = np.hypot((pra - s.ra) * np.cos(np.radians(s.dec)), pde - s.dec) * 3600
        near = float(sep.min()); pt0, pt1 = float(pt.min()), float(pt.max())
        dtmin = float(np.min(np.abs(pt[:, None] - t[None, :])))
    else:
        near = np.nan; pt0 = pt1 = dtmin = np.nan
    times = sorted(set([x.get('r:midpointMjdTai') for x in src if x.get('r:midpointMjdTai')]))
    contemp = any(np.min(np.abs(np.array(times)[:, None] - t[None, :]), axis=1) <= 10) if times else False
    alc = [x for x in ascan.get(s.patch, []) if isinstance(x, dict) and x.get('sid') == 1] if isinstance(ascan.get(s.patch), list) else []
    rows.append(dict(patch=s.patch, row=s.row, star_id=s.star_id, label4=s.label4, ra=s.ra, dec=s.dec, gmag=s.gmag, vtype=s.vtype, pair=s.pair,
                     spherex_visits=';'.join(f'{a:.1f}-{b:.1f}' for a, b, _, _ in V),
                     fink_lsst_alerts_3as=len(fk), alerce_lsst_objects_3as=len(al), antares_lsst_loci_3as=len(an_l),
                     rubin_any_match_3as=bool(len(fk) or len(al) or len(an_l)), rubin_n_sources=len(src),
                     rubin_first_mjd=times[0] if times else np.nan, rubin_last_mjd=times[-1] if times else np.nan,
                     rubin_contemporaneous_pm10d=contemp, rubin_dmag=np.nan, agrees_with_label=np.nan,
                     patch_rubin_alerts_600as_fink=len(pa) if isinstance(pa, list) else np.nan,
                     patch_rubin_objects_0p15deg_alerce=sum(x['n'] for x in alc) if alc else 0,
                     patch_rubin_alert_mjd_min=pt0, patch_rubin_alert_mjd_max=pt1, nearest_patch_rubin_alert_arcsec=near,
                     min_dt_patch_rubin_alert_to_spherex_exposure_d=dtmin,
                     antares_ztf_loci_3as=len(an_z), antares_ztf_ids=';'.join(sorted(set([x['ztf'] for x in an_z if x.get('ztf')] + [i for x in an_z if isinstance(x.get('survey'), dict) and 'ztf' in x['survey'] for i in x['survey']['ztf'].get('id', [])]))),
                     antares_ztf_last_alert_mjd=max([x['t_new'] for x in an_z if x.get('t_new')], default=np.nan)))
D = pd.DataFrame(rows)
D.to_csv(f'{T6}/rubin_crossmatch.csv', index=False, float_format='%.6g')
u = D.drop_duplicates(['patch', 'star_id', 'ra', 'dec'])
print('labelled rows', len(D), 'unique positions', len(u))
print('Rubin match within 3" (rows):', D.rubin_any_match_3as.sum(), ' contemporaneous:', D.rubin_contemporaneous_pm10d.sum())
print('patches with Rubin alerts:', D[D.patch_rubin_alerts_600as_fink > 0].groupby('patch').size().to_dict())
print(D[D.patch_rubin_alerts_600as_fink > 0][['patch', 'label4', 'gmag', 'nearest_patch_rubin_alert_arcsec', 'patch_rubin_alert_mjd_min', 'patch_rubin_alert_mjd_max', 'min_dt_patch_rubin_alert_to_spherex_exposure_d']].to_string())
print('ZTF loci (ANTARES) within 3":', (D.antares_ztf_loci_3as > 0).sum(), 'rows;', pd.crosstab(D.label4, D.antares_ztf_loci_3as > 0))
