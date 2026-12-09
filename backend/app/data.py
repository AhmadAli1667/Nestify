"""Loads the exported listings, stations and districts once at startup."""
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parent.parent / "data"
ROOMS = ["Entire place", "Private room", "Hotel room", "Shared room"]


@dataclass
class Store:
    lat: np.ndarray
    lng: np.ndarray
    price: np.ndarray
    rating: np.ndarray
    reviews: np.ndarray
    guests: np.ndarray
    bedrooms: np.ndarray
    room: np.ndarray
    score: np.ndarray       # booking-model score, 0-100 percentile
    min_nights: np.ndarray
    superhost: np.ndarray
    neighbourhood: list
    name: list
    listing_id: list
    photo: list
    stations: list
    districts: list


def load() -> Store:
    rows = json.loads((DATA / "listings.json").read_text(encoding="utf-8"))
    col = lambda i, dt=float: np.array([r[i] if r[i] is not None else np.nan for r in rows], dtype=dt)
    stations = json.loads((DATA / "stations.json").read_text(encoding="utf-8")) if (DATA / "stations.json").exists() else []
    districts = json.loads((DATA / "districts.json").read_text(encoding="utf-8"))
    return Store(
        lat=col(0), lng=col(1), price=col(2), rating=col(3), reviews=col(4), guests=col(5),
        bedrooms=col(6), room=col(7, int), score=col(8), min_nights=col(9), superhost=col(10, int),
        neighbourhood=[r[11] for r in rows], name=[r[12] for r in rows],
        listing_id=[r[13] for r in rows], photo=[r[14] for r in rows],
        stations=stations, districts=districts,
    )


def haversine_m(lat1, lng1, lat2, lng2):
    """Distance in metres; works on scalars or numpy arrays."""
    lat1, lng1, lat2, lng2 = map(np.radians, (lat1, lng1, lat2, lng2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371000.0 * np.arcsin(np.sqrt(a))


def district_at(store: Store, lat: float, lng: float) -> str:
    """Point-in-polygon over the district outlines (rings are [lat, lng] pairs)."""
    for d in store.districts:
        for ring in d["r"]:
            inside = False
            j = len(ring) - 1
            for i in range(len(ring)):
                ai, oi = ring[i]
                aj, oj = ring[j]
                if (oi > lng) != (oj > lng) and lat < (aj - ai) * (lng - oi) / (oj - oi) + ai:
                    inside = not inside
                j = i
            if inside:
                return d["n"]
    return ""
