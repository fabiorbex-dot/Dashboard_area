import json
from pathlib import Path
from dashboard_engine.aoi_geom import centroid
c=json.loads(Path("Engine/dashboard_engine/data/istat_comuni.json").read_text(encoding="utf-8"))
for code in ["272","110","74","71","75","73","075031","075035","075052"]:
    e=c[code]; lon,lat=centroid(e["ring"])
    print("%s\t%s\t%.5f\t%.5f" % (code, e["name"], lon, lat))
