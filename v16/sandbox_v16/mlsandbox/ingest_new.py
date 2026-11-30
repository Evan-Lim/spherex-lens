"""
Download extra exam-only fields into the SANDBOX (never the repository's
data_cache).  Chosen to be rich in large-amplitude variables (bulge Miras,
globular-cluster variables, Kepler field) and/or near the ecliptic
(asteroids).  Uses the repository's ingest code unchanged; the registry entry
is added only in this process.
"""
import os
import sys

SB = os.path.dirname(os.path.abspath(__file__))
NEW = os.path.join(SB, "newcache")
os.makedirs(NEW, exist_ok=True)
os.environ["SPHEREX_CACHE"] = NEW
os.environ.setdefault("SPHEREX_SNAPSHOT_READS", "false")
sys.path.insert(0, r"C:\Users\User\spherex-lens")

import step1_ingest as ingest  # noqa: E402

# IRSA's SPHEREx SIA times out for 0.1 deg circles (Nov 2026) but answers 0.001 deg in seconds;
# a point query still returns every exposure covering the field centre.
_q = ingest.query_sia2
def _small(ra, dec, radius_deg=0.1, **kw):
    return _q(ra, dec, radius_deg=0.001, **kw)
ingest.query_sia2 = _small

FIELDS = {
    "Baades_Window":  {"ra": 270.9042, "dec": -30.0353, "common": "Baade's Window (bulge)"},
    "M22":            {"ra": 279.0998, "dec": -23.9048, "common": "M22 globular cluster"},
    "M4":             {"ra": 245.8968, "dec": -26.5258, "common": "M4 globular cluster"},
    "Lagoon_M8":      {"ra": 270.9042, "dec": -24.3867, "common": "Lagoon Nebula M8"},
    "M55":            {"ra": 294.9988, "dec": -30.9648, "common": "M55 globular cluster"},
    "Ophiuchus_Plane": {"ra": 258.0000, "dec": -24.0000, "common": "Ophiuchus plane (ecliptic)"},
    "Bulge_North":    {"ra": 268.0000, "dec": -26.5000, "common": "Bulge north of Sgr A*"},
    "Kepler_Field":   {"ra": 290.6667, "dec": 44.5000, "common": "Kepler field centre"},
    # more Galactic-bulge fields: Baade's Window gave the most real questions
    "Bulge_South":    {"ra": 271.5000, "dec": -32.0000, "common": "Bulge south"},
    "Bulge_West":     {"ra": 265.0000, "dec": -31.0000, "common": "Bulge west"},
    "Bulge_East":     {"ra": 273.5000, "dec": -29.0000, "common": "Bulge east"},
    "Bulge_Plaut":    {"ra": 269.5000, "dec": -33.5000, "common": "Bulge, Plaut field"},
    # Magellanic Clouds: thousands of long-period variables per square degree (OGLE)
    "LMC_Bar_W":      {"ra": 79.50, "dec": -69.60, "common": "LMC bar west"},
    "LMC_Bar_E":      {"ra": 83.50, "dec": -69.90, "common": "LMC bar east"},
    "LMC_North":      {"ra": 81.00, "dec": -68.60, "common": "LMC north"},
    "LMC_South":      {"ra": 82.00, "dec": -70.80, "common": "LMC south"},
    "SMC_Bar":        {"ra": 13.20, "dec": -72.80, "common": "SMC bar"},
    "SMC_Wing":       {"ra": 18.50, "dec": -73.20, "common": "SMC wing"},
    # ecliptic, away from the Milky Way (asteroids)
    "Ecl_000":        {"ra": 0.00, "dec": 0.00, "common": "Ecliptic lon 0"},
    "Ecl_030":        {"ra": 27.85, "dec": 11.48, "common": "Ecliptic lon 30"},
    "Ecl_150":        {"ra": 152.15, "dec": 11.48, "common": "Ecliptic lon 150"},
    "Ecl_180":        {"ra": 180.00, "dec": 0.00, "common": "Ecliptic lon 180"},
    "Ecl_210":        {"ra": 207.85, "dec": -11.48, "common": "Ecliptic lon 210"},
    "Ecl_330":        {"ra": 332.15, "dec": -11.48, "common": "Ecliptic lon 330"},
}


def main():
    names = sys.argv[1:] or list(FIELDS)
    for name in names:
        ingest.TARGETS[name] = dict(FIELDS[name], type="Exam")
        try:
            rec = ingest.ingest_target(name)
            print(f"{name}: {'ok' if rec else 'no data'}", flush=True)
        except Exception as e:
            print(f"{name}: FAILED {type(e).__name__}: {e}", flush=True)


if __name__ == "__main__":
    main()
