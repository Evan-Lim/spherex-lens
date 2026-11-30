import pandas as pd
rows=[]
def add(src,codes,cls,sub,note=''):
    for c in codes.split(): rows.append(dict(source=src,code=c,unified_class=cls,subclass=sub,note=note))
# ---------------- VSX (https://www.aavso.org/vsx/index.php?view=about.vartypes)
add('VSX','M',                 'LPV','Mira')
add('VSX','SR SRA SRB SRC SRD SRS', 'LPV','semiregular')
add('VSX','L LB LC LPV',       'LPV','irregular/long-period')
add('VSX','RV RVA RVB',        'pulsator','RV_Tau','type-II Cepheid family')
add('VSX','RRAB RRC RRD RR RR(B) RRAB/BL RRC/BL', 'pulsator','RR_Lyrae')
add('VSX','DCEP DCEPS DCEP(B) CEP CEP(B) DCEPS(B)', 'pulsator','classical_Cepheid')
add('VSX','CW CWA CWB BLHER',  'pulsator','type_II_Cepheid')
add('VSX','ACEP',              'pulsator','anomalous_Cepheid')
add('VSX','DSCT DSCTC HADS HADS(B) SXPHE SXPHE(B) GDOR', 'pulsator','delta_Scuti/gamma_Dor')
add('VSX','BCEP BCEPS SPB ROAP ROAM ZZ ZZA ZZB ZZO V361HYA V1093HER PVTELI BLAP', 'pulsator','other_pulsator')
add('VSX','ACYG',              'pulsator','alpha_Cyg')
add('VSX','EA EB EW E ESD ED EC EP EA/RS EB/RS EW/RS', 'eclipsing','eclipsing_binary')
add('VSX','ELL',               'eclipsing','ellipsoidal','non-eclipsing but orbital-period modulation')
add('VSX','UG UGSS UGSU UGZ UGWZ UGER NL NL/VY VY CV N NA NB NC NR ZAND AM DQ IBWD', 'eruptive','cataclysmic/nova/symbiotic')
add('VSX','RCB DYPER',         'eruptive','R_CrB')
add('VSX','FUOR EXOR UXOR INS INT IN INA INB ISA IS INSA INSB YSO TTS CTTS WTTS', 'eruptive','young_stellar_object')
add('VSX','I IA IB',           'other','irregular_unspecified')
add('VSX','GCAS BE FSCMA LBV SDOR WR', 'eruptive','massive_star_eruptive')
add('VSX','UV UVN FLARE',      'eruptive','flare_star')
add('VSX','ROT BY RS SPOT FKCOM ACV SXARI ELL+ROT', 'other','rotational')
add('VSX','SN SNI SNIA SNIB SNIC SNII', 'eruptive','supernova')
add('VSX','AGN QSO BLLAC GAL', 'other','extragalactic')
add('VSX','VAR MISC NSIN CST S', 'other','unclassified/constant')
# ---------------- Gaia DR3 vari_classifier_result.best_class_name (Rimoldini+2023, https://www.cosmos.esa.int/web/gaia/dr3-papers ; vizier I/358)
add('GaiaDR3','LPV','LPV','long_period_variable')
add('GaiaDR3','RR','pulsator','RR_Lyrae')
add('GaiaDR3','CEP','pulsator','Cepheid')
add('GaiaDR3','DSCT|GDOR|SXPHE','pulsator','delta_Scuti/gamma_Dor')
add('GaiaDR3','BCEP SPB ACYG','pulsator','other_pulsator')
add('GaiaDR3','ECL','eclipsing','eclipsing_binary')
add('GaiaDR3','ELL','eclipsing','ellipsoidal')
add('GaiaDR3','YSO','eruptive','young_stellar_object')
add('GaiaDR3','CV SN MICROLENSING BE|GCAS|SDOR|WR RCB EP','eruptive','eruptive/explosive/transient')
add('GaiaDR3','ACV|CP|MCP|ROAM|ROAP|SXARI RS SOLAR_LIKE','other','rotational/chemically_peculiar')
add('GaiaDR3','AGN GALAXY','other','extragalactic')
add('GaiaDR3','S WD SDB SYST','other','other')
# ---------------- OGLE OCVS (type code as built in track6/ogle; subtype from ident.dat)
add('OGLE','Mira','LPV','Mira')
add('OGLE','SRV','LPV','semiregular')
add('OGLE','OSARG','LPV','OSARG (small-amplitude red giant)')
add('OGLE','RRab RRc RRd aRRd','pulsator','RR_Lyrae')
add('OGLE','DCEP_F DCEP_1O DCEP_2O DCEP_F/1O DCEP_1O/2O DCEP_1O/2O/3O DCEP_2O/3O DCEP_1O/3O DCEP_F/1O/2O','pulsator','classical_Cepheid')
add('OGLE','ACEP_F ACEP_1O','pulsator','anomalous_Cepheid')
add('OGLE','BLHer WVir pWVir RVTau','pulsator','type_II_Cepheid')
add('OGLE','DSCT_singlemode DSCT_multimode','pulsator','delta_Scuti')
add('OGLE','ECL-C ECL-NC ECL-ED ECL ECL-Algol ECL-contact','eclipsing','eclipsing_binary','OGLE-IV ecl subtypes: C=contact, NC=non-contact')
add('OGLE','ELL','eclipsing','ellipsoidal')
add('OGLE','RCB DPV YSO CV','eruptive','eruptive (other OCVS catalogues, not downloaded)')
T=pd.DataFrame(rows).drop_duplicates(['source','code'])
T.to_csv('C:/Users/User/spherex-ml/v18/track6/type_map.csv',index=False)
print(T.groupby(['source','unified_class']).size())
# rule for composite strings, e.g. 'SR|M', 'SRS:', 'CTTS/ROT+CTTS', 'SN Ic'
import re
LUT={(r.source,r.code.upper()):r.unified_class for r in T.itertuples()}
def map_type(code,source='VSX'):
    if code is None or str(code).strip()=='' : return ''
    s=str(code).strip()
    if (source,s.upper()) in LUT: return LUT[(source,s.upper())]
    for tok in re.split(r'[|/+ ]',s.replace(':','').replace('(B)','')):
        if (source,tok.upper()) in LUT: return LUT[(source,tok.upper())]
    return 'other'
if __name__=='__main__':
    import sys; sys.path.insert(0,'C:/Users/User/spherex-ml/v18/track6/scripts')
    from load_labels import labels
    L=labels(); v=L.vtype.unique()
    print({x:map_type(x) for x in v if x})
