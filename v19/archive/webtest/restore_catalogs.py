"""Copy the star catalogues (gaia/wise/vsx) back into data_cache/*_meta.json from this morning's backup.
The re-ingest ran with --skip-catalogs, which wrote empty catalogues. Catalogues depend only on the
field position, so the backup copies are valid. Images/epochs from the new ingest are untouched.
Refuses a field whose position changed."""
import json, glob, os, shutil, time
CACHE = r"C:/Users/User/spherex-lens/data_cache"
BAK = r"C:/Users/User/spherex-ml/v19/cache_meta_backup_20261125"
SAFE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "meta_before_restore_" + time.strftime("%H%M%S"))
os.makedirs(SAFE, exist_ok=True)
for f in sorted(glob.glob(os.path.join(CACHE, "*_meta.json"))):
    name = os.path.basename(f)
    b = os.path.join(BAK, name)
    new, old = json.load(open(f)), json.load(open(b))
    if (new["meta"]["ra"], new["meta"]["dec"]) != (old["meta"]["ra"], old["meta"]["dec"]):
        print(name, "position changed -- skipped"); continue
    shutil.copy2(f, os.path.join(SAFE, name))
    before = {k: len(v) for k, v in (new.get("catalogs") or {}).items()}
    new["catalogs"] = old["catalogs"]
    with open(f, "w") as fh:
        json.dump(new, fh, indent=2)
    print(f"{name:28s} {before} -> {({k: len(v) for k, v in old['catalogs'].items()})}")
print("pre-restore copies in", SAFE)
