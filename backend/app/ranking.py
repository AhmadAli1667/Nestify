"""
Ranking: filter by the user's five inputs, then score what's left.

    match = 0.55 * closeness + 0.15 * price fit + 0.30 * booking score

closeness  = exp(-distance / 2 km)     (halves about every 1.4 km)
price fit  = 1 - price / budget        (cheaper than budget scores higher)
booking    = gradient-boosted model's percentile score / 100
"""
import numpy as np

from .data import ROOMS, Store, district_at, haversine_m

W_CLOSE, W_PRICE, W_QUALITY = 0.55, 0.15, 0.30
MAX_KM = 8


def photo_url(url: str | None, width: int) -> str | None:
    """Airbnb's image CDN resizes on the fly when the path goes through /im/."""
    if not url:
        return None
    url = url.split("?")[0]
    if "/im/" not in url:
        url = url.replace("a0.muscache.com/", "a0.muscache.com/im/", 1)
    return f"{url}?im_w={width}"


def nearest_station(store: Store, lat: float, lng: float, max_m=1200):
    best = None
    for s in store.stations:
        d = float(haversine_m(lat, lng, s["a"], s["o"]))
        if d < max_m and (best is None or d < best["distance_m"]):
            best = {"name": s["n"], "type": s["t"], "distance_m": round(d)}
    return best


def search(store: Store, lat, lng, budget, guests, nights, room="any", min_rating=None, limit=12, max_km=MAX_KM):
    d = haversine_m(lat, lng, store.lat, store.lng)
    near = d <= max_km * 1000
    ok = near & (store.price <= budget) & (store.guests >= guests) & (store.min_nights <= nights)
    if room == "entire":
        ok &= store.room == 0
    elif room == "private":
        ok &= store.room != 0
    if min_rating:
        ok &= (store.rating >= min_rating) & (store.reviews >= 3)

    idx = np.flatnonzero(ok)
    close = np.exp(-d[idx] / 2000)
    fit = 1 - store.price[idx] / budget
    quality = np.nan_to_num(store.score[idx], nan=35) / 100
    match = W_CLOSE * close + W_PRICE * fit + W_QUALITY * quality
    order, seen = [], set()
    for i in idx[np.argsort(-match)].tolist():
        key = (store.name[i].strip().lower(), int(store.price[i]))
        if key in seen:
            continue  # the same host often lists identical flats; show one
        seen.add(key)
        order.append(i)
        if len(order) == limit:
            break
    by_idx = dict(zip(idx.tolist(), zip(match.tolist(), close.tolist(), fit.tolist(), quality.tolist())))

    results = []
    for rank, i in enumerate(order, 1):
        m, c, f, q = by_idx[i]
        dist = float(d[i])
        why = []
        if dist < 1000:
            why.append("Very close")
        elif dist < 2500:
            why.append("Walkable")
        if store.score[i] >= 80:
            why.append(f"Booked more than {int(store.score[i])}% of places")
        if f > 0.4:
            why.append(f"{round(f * 100)}% under budget")
        if store.superhost[i]:
            why.append("Superhost")
        results.append({
            "rank": rank,
            "id": store.listing_id[i],
            "name": store.name[i],
            "neighbourhood": store.neighbourhood[i],
            "lat": float(store.lat[i]), "lng": float(store.lng[i]),
            "price": int(store.price[i]),
            "total": int(store.price[i] * nights),
            "rating": None if np.isnan(store.rating[i]) else round(float(store.rating[i]), 2),
            "reviews": int(store.reviews[i]),
            "room": ROOMS[int(store.room[i])],
            "bedrooms": int(store.bedrooms[i]),
            "guests": int(store.guests[i]),
            "superhost": bool(store.superhost[i]),
            "distance_m": round(dist),
            "walk_min": round(dist / 80),
            "match": round(m * 100),
            "parts": {"closeness": round(c, 3), "price_fit": round(f, 3), "booking": round(q, 3)},
            "why": why[:3],
            "station": nearest_station(store, float(store.lat[i]), float(store.lng[i])),
            "photo": f"/img/{store.listing_id[i]}/720" if store.photo[i] else None,
            "photo_large": f"/img/{store.listing_id[i]}/1200" if store.photo[i] else None,
            "url": f"https://www.airbnb.com/rooms/{store.listing_id[i]}",
        })

    within = d <= 2000
    prices = np.sort(store.price[within])
    stations, seen = [], set()
    for s in sorted(store.stations, key=lambda s: float(haversine_m(lat, lng, s["a"], s["o"]))):
        if (s["n"], s["t"]) in seen:
            continue  # one entry per station, even when each line has its own node
        seen.add((s["n"], s["t"]))
        dm = round(float(haversine_m(lat, lng, s["a"], s["o"])))
        if len(stations) >= 4 and dm > 4000:
            break
        stations.append({"name": s["n"], "type": s["t"], "distance_m": dm, "lat": s["a"], "lng": s["o"]})
        if len(stations) == 40:
            break
    return {
        "results": results,
        "matching": int(ok.sum()),
        "area": {
            "district": district_at(store, lat, lng),
            "stays_within_2km": int(within.sum()),
            "median_price_2km": int(prices[len(prices) // 2]) if len(prices) else None,
            "stations": stations[:4],
            "stations_map": stations,
        },
    }


def price_guide(store: Store, lat, lng) -> dict | None:
    """Typical nightly prices near a point (middle half of listings), by place type.
    Used by the chat to help visitors who don't know what to budget."""
    if lat is None or lng is None:
        lat, lng, where = 41.0370, 28.9850, "central Istanbul"
    else:
        where = district_at(store, lat, lng) or "your area"
    d = haversine_m(lat, lng, store.lat, store.lng)
    out = {"where": where}
    for name, mask in (("entire", store.room == 0), ("private", store.room != 0)):
        for radius in (2000, 4000, 8000):
            p = store.price[mask & (d <= radius)]
            if len(p) >= 40:
                q1, q2, q3 = np.percentile(p, [25, 50, 75])
                out[name] = {"low": float(q1), "mid": float(q2), "high": float(q3), "n": int(len(p)), "radius_km": radius // 1000}
                break
    return out if len(out) > 1 else None
