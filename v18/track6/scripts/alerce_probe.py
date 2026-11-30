import pyvo
s=pyvo.dal.TAPService('https://tap.alerce.online/tap')
for q in ["SELECT * FROM alerce_tap.sid_lut","SELECT TOP 3 * FROM alerce_tap.object","SELECT TOP 2 * FROM alerce_tap.lsst_dia_object","SELECT TOP 2 * FROM alerce_tap.lsst_detection",
          "SELECT table_name, nrows FROM tap_schema.tables WHERE table_name LIKE 'alerce_tap.%'"]:
    try:
        t=s.run_sync(q,timeout=120).to_table(); print(q); print(t)
    except Exception as e: print(q,'ERR',e)
