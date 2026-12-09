"""
Listing photos: the cover photo from the dataset, plus the full gallery read from
the listing's Airbnb page. Every image goes through our server and is cached on
disk, because some networks can't reach Airbnb's image servers directly.
"""
import hashlib
import json
import logging
import re
import time

import httpx

from .store_db import db

log = logging.getLogger("nestify.photos")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
           "Accept-Language": "en-US,en;q=0.9"}


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(25, connect=4), follow_redirects=True, headers=HEADERS)
SAFE_PATH = re.compile(r"^[A-Za-z0-9/_.\-]{8,300}$")
WIDTHS = (480, 720, 1200)


def sources(path: str, width: int) -> list[str]:
    """`path` is what follows /pictures/ on Airbnb's CDN. Direct first, then the wsrv.nl relay."""
    return [f"https://a0.muscache.com/im/pictures/{path}?im_w={width}",
            f"https://wsrv.nl/?url=a0.muscache.com/pictures/{path}&w={width}&output=jpg&q=85"]


def path_of(url: str | None) -> str | None:
    if not url:
        return None
    m = re.search(r"muscache\.com/(?:im/)?pictures/([^?\"'\\\s]+)", url)
    return m.group(1) if m and SAFE_PATH.match(m.group(1)) else None


async def fetch_image(path: str, width: int, cache_dir) -> bytes | None:
    f = cache_dir / f"{hashlib.sha1(path.encode()).hexdigest()}_{width}.jpg"
    if f.exists():
        return f.read_bytes()
    async with client() as http:
        for url in sources(path, width):
            try:
                r = await http.get(url)
                r.raise_for_status()
                if r.headers.get("content-type", "").startswith("image/"):
                    f.write_bytes(r.content)
                    return r.content
            except httpx.HTTPError as e:
                log.warning("photo via %s failed: %r", url.split("/")[2], e)
    return None


SKIP = ("user/", "airbnb-platform-assets", "AirbnbPlatformAssets", "search-bar", "airflow", "mediaverse", "guest-favorite", "pro_photography")


async def gallery(listing_id: str, cover_url: str | None) -> list[str]:
    """Photo paths for a listing, read once from its Airbnb page, then kept in the database."""
    row = db().execute("SELECT paths FROM gallery WHERE id = ?", (listing_id,)).fetchone()
    if row:
        return json.loads(row[0])
    paths = []
    cover = path_of(cover_url)
    if cover:
        paths.append(cover)
    try:
        async with client() as http:
            r = await http.get(f"https://www.airbnb.com/rooms/{listing_id}")
        r.raise_for_status()
        for m in re.finditer(r"https://a0\.muscache\.com/(?:im/)?pictures/([^?\"'\\\s]+\.(?:jpe?g|png|webp))", r.text, re.I):
            p = m.group(1)
            if any(s in p for s in SKIP) or not SAFE_PATH.match(p) or p in paths:
                continue
            paths.append(p)
            if len(paths) >= 30:
                break
    except httpx.HTTPError as e:
        log.warning("gallery for %s failed: %r", listing_id, e)
        return paths  # don't cache a failure; try again next time
    if len(paths) <= 1:
        log.warning("gallery for %s: no photos on the page (blocked?), not caching", listing_id)
        return paths  # try again next time instead of keeping a one-photo gallery
    db().execute("INSERT OR REPLACE INTO gallery VALUES (?, ?, ?)", (listing_id, json.dumps(paths), int(time.time())))
    db().commit()
    return paths
