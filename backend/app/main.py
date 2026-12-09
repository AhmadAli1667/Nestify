"""
Nestify API + website.

Run from the backend folder:
    uvicorn app.main:app --reload
then open http://127.0.0.1:8000
"""
import logging
import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

import time  # noqa: E402

from fastapi import FastAPI, Request  # noqa: E402
import httpx  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from fastapi.middleware.gzip import GZipMiddleware  # noqa: E402
from fastapi.responses import FileResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import re  # noqa: E402
from urllib.parse import quote  # noqa: E402

from . import intake, nearby, photos, ranking, store_db  # noqa: E402
from . import data  # noqa: E402
from .data import load  # noqa: E402

logging.basicConfig(level=logging.INFO)
FRONTEND = Path(__file__).resolve().parent.parent.parent / "frontend"

store = load()
app = FastAPI(title="Nestify")
app.add_middleware(GZipMiddleware, minimum_size=1000)
PHOTO_CACHE = store_db.CACHE / "photos"
COVER = dict(zip(store.listing_id, store.photo))


class SearchIn(BaseModel):
    lat: float = Field(ge=40.8, le=41.35)
    lng: float = Field(ge=28.4, le=29.5)
    budget: float = Field(gt=0)
    guests: int = Field(ge=1, le=16)
    nights: int = Field(ge=1, le=365)
    room: Literal["any", "entire", "private"] = "any"
    min_rating: float | None = None
    max_km: float = Field(default=8, ge=0.5, le=25)
    limit: int = Field(default=12, ge=1, le=30)


class Msg(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=2000)


class ChatIn(BaseModel):
    messages: list[Msg] = Field(min_length=1, max_length=40)
    known: dict = {}
    mode: Literal["intake", "refine"] = "intake"


@app.get("/api/health")
def health():
    return {"ok": True, "listings": int(len(store.price)), "stations": len(store.stations)}


@app.post("/api/search")
def search(q: SearchIn):
    out = ranking.search(store, q.lat, q.lng, q.budget, q.guests, q.nights, q.room, q.min_rating, q.limit, q.max_km)
    for r in out["results"]:
        r["photo_path"] = photos.path_of(COVER.get(r["id"]))  # lets the browser load it from the image CDN directly
    return out


CHAT_LIMIT = int(os.getenv("NESTIFY_CHAT_LIMIT", "40"))  # chat messages per visitor per 10 minutes
_chat_hits: dict[str, list[float]] = {}


def _allow_chat(ip: str) -> bool:
    """Simple per-visitor limit so a public site can't run up the AI bill."""
    now = time.time()
    hits = [t for t in _chat_hits.get(ip, []) if now - t < 600]
    if len(hits) >= CHAT_LIMIT:
        _chat_hits[ip] = hits
        return False
    hits.append(now)
    _chat_hits[ip] = hits
    if len(_chat_hits) > 5000:
        _chat_hits.clear()
    return True


@app.post("/api/chat")
async def chat(q: ChatIn, request: Request):
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    if not _allow_chat(ip):
        raise HTTPException(429, "Too many messages. Wait a few minutes and try again.")
    guide = lambda lat, lng: ranking.price_guide(store, lat, lng)  # noqa: E731
    return await intake.chat([m.model_dump() for m in q.messages], q.known, q.mode, guide)


@app.get("/api/nearby")
async def around(lat: float, lng: float, radius: int = 600):
    return await nearby.nearby(lat, lng, max(200, min(radius, 1500)))


def _image_response(data: bytes | None):
    if data is None:
        raise HTTPException(502, "Photo unavailable")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800"})


@app.get("/img/{listing_id}/{width}")
async def cover_image(listing_id: str, width: int):
    """A listing's cover photo, cached on disk."""
    path = photos.path_of(COVER.get(listing_id))
    if width not in photos.WIDTHS or not path:
        raise HTTPException(404)
    return _image_response(await photos.fetch_image(path, width, PHOTO_CACHE))


@app.get("/photo")
async def gallery_image(p: str, w: int = 1200):
    """Any listing photo from Airbnb's CDN, by its path after /pictures/."""
    if w not in photos.WIDTHS or not photos.SAFE_PATH.match(p):
        raise HTTPException(404)
    return _image_response(await photos.fetch_image(p, w, PHOTO_CACHE))


@app.get("/api/listing/{listing_id}")
async def listing(listing_id: str):
    """Everything about one place for the popup: details from the dataset plus its photo gallery."""
    if not listing_id.isdigit():
        raise HTTPException(404)
    d = store_db.details(listing_id)
    if d is None:
        raise HTTPException(404)
    paths = await photos.gallery(listing_id, d.get("picture_url"))
    d["photo_paths"] = paths
    d["photos"] = [f"/photo?p={quote(p)}&w=1200" for p in paths]
    d["thumbs"] = [f"/photo?p={quote(p)}&w=480" for p in paths]
    d["host_picture"] = (f"/photo?p={quote(hp)}&w=480" if (hp := photos.path_of(d.get("host_picture_url"))) else None)
    return d


class SessionIn(BaseModel):
    data: dict


@app.get("/api/session/{sid}")
def get_session(sid: str):
    if not re.fullmatch(r"[A-Za-z0-9-]{8,64}", sid):
        raise HTTPException(404)
    return store_db.load_session(sid) or {}


@app.put("/api/session/{sid}")
def put_session(sid: str, q: SessionIn):
    """The chat, the answers so far and the current search, so a visitor can pick up where they left off."""
    if not re.fullmatch(r"[A-Za-z0-9-]{8,64}", sid) or len(str(q.data)) > 200_000:
        raise HTTPException(400)
    store_db.save_session(sid, q.data)
    return {"ok": True}


@app.get("/api/config")
def config():
    """Settings the browser needs. The Google key is meant for the browser (Maps Embed API);
    restrict it to your site's address in Google Cloud Console."""
    key = os.getenv("GOOGLE_MAPS_API_KEY") or None
    return {"google_maps_key": key}


AREAS = [
    ("levent", "Levent", 41.0790, 29.0110, "Business district with skyscrapers, on the M2 metro"),
    ("maslak", "Maslak", 41.1086, 29.0200, "Office towers and ITU campus, north end of the M2"),
    ("besiktas", "Beşiktaş", 41.0430, 29.0050, "Lively student area on the Bosphorus"),
    ("kadikoy", "Kadıköy", 40.9910, 29.0270, "Asian side: cafés, markets and ferries"),
    ("taksim", "Taksim", 41.0370, 28.9850, "City centre around İstiklal Avenue"),
    ("karakoy", "Karaköy", 41.0225, 28.9770, "Galata Bridge, galleries and ferry piers"),
]


@app.get("/api/areas")
def areas():
    """Popular areas with real numbers from the listings: stays within 1.5 km and a typical price."""
    import numpy as np
    out = []
    for slug, name, lat, lng, blurb in AREAS:
        d = data.haversine_m(lat, lng, store.lat, store.lng)
        near = d <= 1500
        entire = store.price[near & (store.room == 0)]
        out.append({"slug": slug, "name": name, "blurb": blurb, "lat": lat, "lng": lng,
                    "stays": int(near.sum()), "typical": int(np.median(entire)) if len(entire) else None,
                    "image": f"/static/areas/{slug}.jpg"})
    return out


INDEX = {lid: i for i, lid in enumerate(store.listing_id)}


def _listing_hit(r: dict) -> dict:
    """A search hit for one listing, with what the popup needs."""
    i = INDEX.get(r["id"])
    lat, lng = (float(store.lat[i]), float(store.lng[i])) if i is not None else (None, None)
    return {"kind": "listing", "id": r["id"], "name": r["name"], "neighbourhood": r["neighbourhood"],
            "room": ranking.ROOMS[int(store.room[i])] if i is not None else r["room_type"],
            "price": int(r["price"]) if r["price"] else None, "rating": r["rating"], "reviews": r["number_of_reviews"],
            "host": r["host_name"], "lat": lat, "lng": lng,
            "station": ranking.nearest_station(store, lat, lng) if lat is not None else None,
            "photo": f"/img/{r['id']}/480" if COVER.get(r["id"]) else None,
            "photo_large": f"/img/{r['id']}/1200" if COVER.get(r["id"]) else None,
            "photo_path": photos.path_of(COVER.get(r["id"])),
            "url": f"https://www.airbnb.com/rooms/{r['id']}"}


@app.get("/api/find")
async def find(q: str = ""):
    """The header search: areas and places, metro/ferry stops, listings and hosts in one go."""
    q = q.strip()[:60]
    if len(q) < 2:
        return {"q": q, "places": [], "stations": [], "listings": [], "hosts": []}
    nq = intake.norm(q)
    places, seen = [], set()
    for slug, name, lat, lng, blurb in AREAS:
        if nq in intake.norm(name):
            places.append({"kind": "place", "name": name, "sub": blurb, "lat": lat, "lng": lng}); seen.add(intake.norm(name))
    for key, (lat, lng, name) in intake.PLACES.items():
        if nq in key and intake.norm(name) not in seen:
            places.append({"kind": "place", "name": name, "sub": "Neighbourhood or landmark", "lat": lat, "lng": lng}); seen.add(intake.norm(name))
    for d in store.districts:
        if nq in intake.norm(d["n"]) and intake.norm(d["n"]) not in seen:
            ring = max(d["r"], key=len)
            places.append({"kind": "place", "name": d["n"], "sub": "District",
                           "lat": sum(p[0] for p in ring) / len(ring), "lng": sum(p[1] for p in ring) / len(ring)})
            seen.add(intake.norm(d["n"]))
    stations, sseen = [], set()
    for s in store.stations:
        if nq in intake.norm(s["n"]) and (s["n"], s["t"]) not in sseen:
            stations.append({"kind": "station", "name": s["n"], "sub": s["t"], "lat": s["a"], "lng": s["o"]}); sseen.add((s["n"], s["t"]))
    listing_words = r"(view|room|flat|apartment|apt|studio|cozy|cosy|luxury|house|home|suite|loft|bed|bedroom|pool|terrace|balcony|garden|modern|new)"
    if not places and not stations and len(q) >= 3 and not re.search(listing_words, nq):
        geo = await intake.geocode(q)
        if geo:
            places.append({"kind": "place", "name": q, "sub": "Found on the map", "lat": geo[0], "lng": geo[1]})
    return {"q": q, "places": places[:6], "stations": stations[:5],
            "listings": [_listing_hit(r) for r in store_db.find_listings(q)],
            "hosts": store_db.find_hosts(q)}


@app.get("/api/places-index")
def places_index():
    """Every searchable place (areas, landmarks, districts, stops), sent once so the
    browser can suggest them instantly while the visitor types."""
    out, seen = [], set()
    def add(kind, name, sub, lat, lng, rank):
        key = (intake.norm(name), kind if kind == "station" else "place", sub if kind == "station" else "")
        if key in seen:
            return
        seen.add(key)
        out.append({"kind": kind, "name": name, "sub": sub, "lat": round(lat, 5), "lng": round(lng, 5), "rank": rank,
                    "key": intake.norm(name)})
    for slug, name, lat, lng, blurb in AREAS:
        add("place", name, blurb, lat, lng, 0)
    for key, (lat, lng, name) in intake.PLACES.items():
        add("place", name, "Neighbourhood or landmark", lat, lng, 1)
    for d in store.districts:
        ring = max(d["r"], key=len)
        add("place", d["n"], "District", sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring), 2)
    for st in store.stations:
        add("station", st["n"], f"{st['t']} stop", st["a"], st["o"], 3)
    return out


@app.get("/api/host")
def host(name: str):
    """All listings by one host."""
    return {"host": name, "listings": [_listing_hit(r) for r in store_db.host_listings(name[:80])]}


@app.get("/api/showcase")
def showcase(n: int = 6):
    """A few well-booked, well-rated listings' photos for the start page."""
    import numpy as np
    good = np.flatnonzero((store.score >= 95) & (store.rating >= 4.9) & (store.reviews >= 50))
    pick = good[np.linspace(0, len(good) - 1, num=min(n, len(good))).astype(int)] if len(good) else []
    return [f"/img/{store.listing_id[i]}/480" for i in pick if store.photo[i]]


@app.get("/api/points")
def points():
    """Every listing's position and price, for the map's background dots."""
    return [[round(float(a), 5), round(float(o), 5), int(p)] for a, o, p in zip(store.lat, store.lng, store.price)]


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(FRONTEND / "icon.png", media_type="image/png")


@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")


@app.get("/s/{code}")
def shortlist(code: str):
    """A shortlist link from the chat. The code holds the whole search, so the page rebuilds it."""
    return FileResponse(FRONTEND / "index.html")
