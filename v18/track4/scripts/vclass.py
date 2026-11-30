"""L3 vocabulary: VSX / ASAS-SN / Gaia DR3 / OGLE variability codes -> {LPV, pulsator, eclipsing, eruptive, other, none}.
Composite VSX types ('SR|M', 'EA+BY', 'RRAB/BL', 'E:') are split on | + / , ; uncertainty ':' is dropped; the first
token with a known class wins.  Prefers track6/type_map.csv (code,vclass) when present."""
import csv, os, re
T4 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T6MAP = os.path.join(r"C:/Users/User/spherex-ml", "v18", "track6", "type_map.csv")
CLASSES = ("LPV", "pulsator", "eclipsing", "eruptive", "other", "none")
BASE = {
    "LPV": "M MIRA SR SRA SRB SRC SRD SRS L LB LC LPV OSARG SARV MIRAS SRV",
    "pulsator": ("RR RRAB RRC RRD RRAB/BL RRLYR ARRD DCEP DCEPS DCEP(B) CEP CEP(B) CW CWA CWB ACEP ACEPS T2CEP BLAP BLBOO BCEP BCEPS "
                 "DSCT DSCTC HADS SXPHE GDOR RV RVA RVB ZZ ZZA ZZB ZZO ROAP ROAM SPB PVTEL PPN DSCT|GDOR|SXPHE CEPF CEP1O CEPF1O CEP1O2O "
                 "RRLYR CEPHEID HB BCEP|SPB SLR V361HYA V1093HER PULS"),
    "eclipsing": "E EA EB EW EC ED ESD ELL ECL EP AR D DM DS DW KE KW SD GS PN WD WR-ECL EB/KE EA/DM ECLIPSING HW",
    "eruptive": ("UV UVN FU FUOR INS IN INA INB INT INSA INSB INST IS ISA ISB CV N NA NB NC NL NR UG UGSU UGSS UGZ UGWZ UGER AM "
                 "ZAND GCAS BE SDOR WR RCB DYPER EXOR UXOR YSO TTS CTTS WTTS CTTS/ROT TTS/ROT DIP SN SNI SNII SNIA SNIB SNIC "
                 "SN II SN IA SN IC SN IB SN II-P SN IIN SN IIB FSCMA LBV BE|GCAS|SDOR|WR CV|NL NL/VY IBWD SNR ERUPTIVE FLARE"),
    "other": ("ROT BY RS ACV ACVO SXARI ELL? MISC VAR VBD S SOLAR_LIKE AGN QSO BLLAC GAL ACV|CP|MCP|ROAM|ROAP|SXARI MICROLENSING "
              "CST NSIN SIN PER HMXB LMXB X XB XN CP MCP RPHS PSR LERI HADS(B)? ROT? BY? I IA IB L: *"),
}
OGLE = {"RRab": "pulsator", "RRc": "pulsator", "RRd": "pulsator", "aRRd": "pulsator", "CEP": "pulsator", "T2CEP": "pulsator",
        "ACEP": "pulsator", "DSCT": "pulsator", "ECL": "eclipsing", "ELL": "eclipsing", "Mira": "LPV", "OSARG": "LPV", "SRV": "LPV"}


def _load():
    m = {}
    for cls, codes in BASE.items():
        for c in codes.split():
            m.setdefault(c.upper(), cls)
    for c, cls in OGLE.items():
        m[c.upper()] = cls
    src = "track4"
    if os.path.exists(T6MAP):
        try:
            for r in csv.DictReader(open(T6MAP)):
                code = (r.get("code") or r.get("type") or "").strip().upper()
                cls = (r.get("unified_class") or r.get("vclass") or r.get("class") or "").strip()
                if code and cls in CLASSES:
                    m[code] = cls
            src = "track6"
        except Exception:
            pass
    return m, src


MAP, MAP_SOURCE = _load()


def vclass(code, is_var=True):
    if code is None or str(code).strip() in ("", "nan", "None"):
        return "other" if is_var else "none"
    s = str(code).strip().upper()
    if s in MAP:
        return MAP[s]
    for tok in re.split(r"[|+/,;]", s):
        t = tok.strip().rstrip(":").strip()
        if t in MAP:
            return MAP[t]
        t2 = re.sub(r"[\(\[].*$", "", t).strip()
        if t2 in MAP:
            return MAP[t2]
    return "other"


def write_csv(path, extra_codes=()):
    rows = {}
    for cls, codes in BASE.items():
        for c in codes.split():
            rows[c] = ("vsx/gaia/asassn", vclass(c))
    for c in OGLE:
        rows["OGLE:" + c] = ("ogle", OGLE[c])
    for c in extra_codes:
        if c and c not in rows:
            rows[c] = ("observed", vclass(c))
    with open(path, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["code", "source", "vclass"])
        for c in sorted(rows):
            w.writerow([c, *rows[c]])
