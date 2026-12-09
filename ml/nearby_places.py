"""
Nearby places lookup: given (lat, lon, radius_m), returns what's around that
point, grouped into categories (food, health, education, shopping, ...).

Uses the Overpass API (OpenStreetMap) - free, no API key, no billing account.
This is the "what's around this stay / this pinned point" feature: feed it
a listing's coordinates or the user's pinned point and show category counts
plus the nearest few places in each one.
"""
import sys, io, json, math, time
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import requests

OVERPASS_URL = "https://lz4.overpass-api.de/api/interpreter"

# OSM amenity/shop value -> friendly category
CATEGORY_MAP = {
    "restaurant": "food", "cafe": "food", "fast_food": "food", "food_court": "food",
    "hospital": "health", "clinic": "health", "pharmacy": "health", "dentist": "health", "doctors": "health",
    "school": "education", "university": "education", "college": "education", "library": "education",
    "bank": "finance", "atm": "finance",
    "supermarket": "shopping", "convenience": "shopping", "marketplace": "shopping", "mall": "shopping", "department_store": "shopping",
    "mosque": "worship", "place_of_worship": "worship",
    "fuel": "fuel",
    "police": "safety",
    "bus_station": "transport", "bus_stop": "transport", "fuel_station": "transport",
    "gym": "fitness", "fitness_centre": "fitness",
    "park": "recreation",
}

R_EARTH_M = 6371000.0


def haversine_m(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * R_EARTH_M * math.asin(math.sqrt(a))


def _build_query(lat, lon, radius_m):
    return f"""
[out:json][timeout:25];
(
  node["amenity"](around:{radius_m},{lat},{lon});
  way["amenity"](around:{radius_m},{lat},{lon});
  node["shop"](around:{radius_m},{lat},{lon});
  way["shop"](around:{radius_m},{lat},{lon});
);
out center;
"""


def get_nearby_places(lat, lon, radius_m=500, max_per_category=5, timeout=45, retries=3):
    """Query Overpass for everything tagged amenity/shop within radius_m
    metres of (lat, lon). Returns category counts plus the nearest few
    places per category, sorted by distance.

    The public Overpass instance throttles/times out under load, so a
    failed attempt is retried with a short backoff before giving up."""
    query = _build_query(lat, lon, radius_m)
    headers = {"User-Agent": "Nestify-NearbyPlaces/1.0 (semester AI project)"}

    last_error = None
    for attempt in range(retries):
        try:
            resp = requests.post(OVERPASS_URL, data={"data": query}, headers=headers, timeout=timeout)
            resp.raise_for_status()
            elements = resp.json().get("elements", [])
            break
        except (requests.exceptions.RequestException, ValueError) as e:
            last_error = e
            if attempt < retries - 1:
                time.sleep(5)
    else:
        raise RuntimeError(f"Overpass API failed after {retries} attempts: {last_error}")

    by_category = {}
    for el in elements:
        tags = el.get("tags", {})
        raw_type = tags.get("amenity") or tags.get("shop")
        if not raw_type:
            continue
        category = CATEGORY_MAP.get(raw_type, "other")

        if "lat" in el:
            place_lat, place_lon = el["lat"], el["lon"]
        elif "center" in el:
            place_lat, place_lon = el["center"]["lat"], el["center"]["lon"]
        else:
            continue

        distance_m = round(haversine_m(lat, lon, place_lat, place_lon))
        by_category.setdefault(category, []).append({
            "name": tags.get("name", "(unnamed)"),
            "type": raw_type,
            "distance_m": distance_m,
        })

    result = {"query_point": {"lat": lat, "lon": lon}, "radius_m": radius_m, "total_pois": len(elements), "categories": {}}
    for category, places in by_category.items():
        places.sort(key=lambda p: p["distance_m"])
        result["categories"][category] = {
            "count": len(places),
            "nearest": places[:max_per_category],
        }
    return result


if __name__ == "__main__":
    # Demo point: Blue Area, Islamabad (a common "host office" landmark)
    lat, lon, radius_m = 33.7177, 73.0658, 500

    print(f"Querying Overpass for amenities within {radius_m}m of ({lat}, {lon}) ...")
    data = get_nearby_places(lat, lon, radius_m)

    print(f"\nFound {data['total_pois']} points of interest, {len(data['categories'])} categories\n")
    for category, info in sorted(data["categories"].items(), key=lambda kv: -kv[1]["count"]):
        print(f"{category:<12} {info['count']:>3} nearby")
        for p in info["nearest"]:
            print(f"    {p['distance_m']:>4}m  {p['name']}  ({p['type']})")

    with open("nearby_places_demo.json", "w") as f:
        json.dump(data, f, indent=2)
    print("\nSaved nearby_places_demo.json")
