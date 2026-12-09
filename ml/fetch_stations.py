"""
Download Istanbul metro, rail, funicular and ferry stops from OpenStreetMap
(Overpass API) into backend/data/stations.json as [{n, t, a, o}, ...]
(name, type, latitude, longitude).

Usage: python -E ml/fetch_stations.py
The public Overpass server is often busy; the script retries with backoff.
"""
import json, time
from pathlib import Path
import httpx

OUT = Path(__file__).parent.parent / "backend" / "data" / "stations.json"
QUERY = """[out:json][timeout:120];
(node["railway"="station"](40.80,28.50,41.35,29.45);
 node["railway"="tram_stop"](40.80,28.50,41.35,29.45);
 node["amenity"="ferry_terminal"](40.80,28.50,41.35,29.45););
out body;"""
KIND = {"subway": "Metro", "light_rail": "Tram", "tram": "Tram", "funicular": "Funicular"}


def fetch():
    wait = 10
    for _ in range(5):
        try:
            r = httpx.post("https://overpass-api.de/api/interpreter", data={"data": QUERY},
                           headers={"User-Agent": "nestify-student-project"}, timeout=180)
            r.raise_for_status()
            return r.json()["elements"]
        except (httpx.HTTPError, ValueError) as e:
            print(f"Overpass failed ({e}); retrying in {wait}s")
            time.sleep(wait)
            wait *= 2
    raise SystemExit("Overpass is unavailable, try again later.")


out, seen = [], set()
for x in fetch():
    t = x.get("tags", {})
    name = t.get("name:en") or t.get("name")
    if not name:
        continue
    if t.get("amenity") == "ferry_terminal":
        kind = "Ferry"
    elif t.get("railway") == "tram_stop":
        kind = "Tram"
    else:
        kind = KIND.get(t.get("station"), "Rail")
    key = (name, kind, round(x["lat"], 3), round(x["lon"], 3))
    if key in seen:
        continue
    seen.add(key)
    out.append({"n": name, "t": kind, "a": round(x["lat"], 5), "o": round(x["lon"], 5)})

OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(f"{len(out)} stops -> {OUT}")
