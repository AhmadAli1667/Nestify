"""What's around a point: everyday places from OpenStreetMap (Overpass API).
Results are cached per ~100 m cell, since the public server is slow and rate-limited."""
import logging
import math

import httpx

log = logging.getLogger("nestify.nearby")
SERVERS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]

CATEGORIES = {
    "Groceries": {"shop": ["supermarket", "convenience", "greengrocer", "bakery"]},
    "Cafés & food": {"amenity": ["cafe", "restaurant", "fast_food"]},
    "Pharmacy & health": {"amenity": ["pharmacy", "clinic", "hospital", "doctors"]},
    "Gym": {"leisure": ["fitness_centre"], "amenity": ["gym"]},
    "Parks": {"leisure": ["park"]},
    "Laundry": {"shop": ["laundry", "dry_cleaning"]},
}
_cache: dict[tuple, dict] = {}


def _dist(lat1, lng1, lat2, lng2):
    r = math.radians
    a = math.sin(r(lat2 - lat1) / 2) ** 2 + math.cos(r(lat1)) * math.cos(r(lat2)) * math.sin(r(lng2 - lng1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(a))


def _category(tags):
    for cat, rule in CATEGORIES.items():
        for key, values in rule.items():
            if tags.get(key) in values:
                return cat
    return None


async def nearby(lat: float, lng: float, radius_m: int = 600) -> dict:
    key = (round(lat, 3), round(lng, 3), radius_m)
    if key in _cache:
        return _cache[key]
    parts = []
    for rule in CATEGORIES.values():
        for k, values in rule.items():
            parts.append(f'nwr["{k}"~"^({"|".join(values)})$"](around:{radius_m},{lat},{lng});')
    query = f"[out:json][timeout:25];({''.join(parts)});out center 400;"
    elements = None
    async with httpx.AsyncClient(timeout=30) as client:
        for url in SERVERS:
            try:
                r = await client.post(url, data={"data": query}, headers={"User-Agent": "Nestify/0.1 (student project)"})
                r.raise_for_status()
                elements = r.json().get("elements", [])
                break
            except (httpx.HTTPError, ValueError) as e:
                log.warning("Overpass %s failed: %r", url, e)
    if elements is None:
        return {"ok": False, "radius_m": radius_m, "categories": []}

    groups: dict[str, list] = {}
    for el in elements:
        tags = el.get("tags", {})
        cat = _category(tags)
        plat = el.get("lat") or el.get("center", {}).get("lat")
        plng = el.get("lon") or el.get("center", {}).get("lon")
        if not cat or plat is None:
            continue
        groups.setdefault(cat, []).append({
            "name": tags.get("name:en") or tags.get("name") or cat.split(" ")[0],
            "distance_m": round(_dist(lat, lng, plat, plng)),
            "lat": plat, "lng": plng,
        })
    cats = []
    for cat in CATEGORIES:
        items = sorted(groups.get(cat, []), key=lambda x: x["distance_m"])
        cats.append({"name": cat, "count": len(items), "nearest": items[:3]})
    out = {"ok": True, "radius_m": radius_m, "categories": cats}
    _cache[key] = out
    return out
