"""
SQLite storage.

data/details.db   built by ml/export_details.py: full listing details (read-only)
cache/nestify.db  created at runtime: saved chat sessions and listing photo galleries
"""
import json
import sqlite3
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
CACHE = BACKEND / "cache"
CACHE.mkdir(exist_ok=True)
(CACHE / "photos").mkdir(exist_ok=True)

_db = None
_details = None


def db() -> sqlite3.Connection:
    global _db
    if _db is None:
        _db = sqlite3.connect(CACHE / "nestify.db", check_same_thread=False)
        _db.execute("CREATE TABLE IF NOT EXISTS session (id TEXT PRIMARY KEY, updated INTEGER, data TEXT)")
        _db.execute("CREATE TABLE IF NOT EXISTS gallery (id TEXT PRIMARY KEY, paths TEXT, fetched INTEGER)")
        _db.commit()
    return _db


def details(listing_id: str) -> dict | None:
    global _details
    if _details is None:
        path = BACKEND / "data" / "details.db"
        if not path.exists():
            return None
        _details = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
        _details.row_factory = sqlite3.Row
    row = _details.execute("SELECT * FROM listing WHERE id = ?", (listing_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["amenities"] = json.loads(d["amenities"] or "[]")
    return d


def load_session(sid: str) -> dict | None:
    row = db().execute("SELECT data FROM session WHERE id = ?", (sid,)).fetchone()
    return json.loads(row[0]) if row else None


def save_session(sid: str, data: dict) -> None:
    db().execute("INSERT OR REPLACE INTO session VALUES (?, ?, ?)", (sid, int(time.time()), json.dumps(data, ensure_ascii=False)))
    db().commit()


def _det():
    details("0")  # opens the read-only connection
    return _details


def find_listings(q: str, limit: int = 6) -> list[dict]:
    like = f"%{q}%"
    rows = _det().execute(
        """SELECT id, name, neighbourhood, room_type, price, rating, number_of_reviews, host_name
           FROM listing WHERE name LIKE ? OR neighbourhood LIKE ?
           ORDER BY (rating IS NULL), number_of_reviews DESC LIMIT ?""", (like, like, limit)).fetchall()
    return [dict(r) for r in rows]


def find_hosts(q: str, limit: int = 5) -> list[dict]:
    rows = _det().execute(
        """SELECT host_name, COUNT(*) AS listings, ROUND(AVG(rating), 2) AS rating, MAX(host_is_superhost) AS superhost
           FROM listing WHERE host_name LIKE ? GROUP BY host_name
           ORDER BY listings DESC LIMIT ?""", (f"{q}%", limit)).fetchall()
    return [dict(r) for r in rows]


def host_listings(name: str, limit: int = 30) -> list[dict]:
    rows = _det().execute(
        """SELECT id, name, neighbourhood, room_type, price, rating, number_of_reviews, host_name
           FROM listing WHERE host_name = ? ORDER BY number_of_reviews DESC LIMIT ?""", (name, limit)).fetchall()
    return [dict(r) for r in rows]
