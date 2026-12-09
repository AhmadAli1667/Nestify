"""
Full details for every listing the site can show, into a small SQLite database
(backend/data/details.db) that the listing popup reads from.

Usage: python -E ml/export_details.py
"""
import html
import json
import re
import sqlite3
from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent
SRC = HERE / "data" / "istanbul" / "listings.csv.gz"
LISTINGS = HERE.parent / "backend" / "data" / "listings.json"
OUT = HERE.parent / "backend" / "data" / "details.db"


def clean(text):
    """Inside Airbnb descriptions contain <br /> tags and HTML entities."""
    if not isinstance(text, str):
        return None
    text = re.sub(r"<br\s*/?>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip() or None


def num(v):
    return None if pd.isna(v) else float(v)


wanted = {r[13] for r in json.loads(LISTINGS.read_text(encoding="utf-8"))}
df = pd.read_csv(SRC, low_memory=False)
df["id"] = df["id"].astype(str)
df = df[df["id"].isin(wanted)]

OUT.unlink(missing_ok=True)
db = sqlite3.connect(OUT)
db.execute("""CREATE TABLE listing (
  id TEXT PRIMARY KEY, name TEXT, description TEXT, neighborhood_overview TEXT,
  property_type TEXT, room_type TEXT, accommodates INTEGER, bedrooms REAL, beds REAL,
  bathrooms_text TEXT, amenities TEXT, price REAL, minimum_nights INTEGER, maximum_nights INTEGER,
  rating REAL, accuracy REAL, cleanliness REAL, checkin REAL, communication REAL, location REAL, value REAL,
  number_of_reviews INTEGER, reviews_per_month REAL, first_review TEXT, last_review TEXT,
  host_name TEXT, host_since TEXT, host_is_superhost INTEGER, host_picture_url TEXT, host_listings INTEGER,
  neighbourhood TEXT, picture_url TEXT, listing_url TEXT, availability_365 INTEGER)""")
rows = []
for r in df.itertuples():
    try:
        amen = json.loads(r.amenities) if isinstance(r.amenities, str) else []
    except ValueError:
        amen = []
    price = pd.to_numeric(str(r.price).replace("$", "").replace(",", ""), errors="coerce")
    rows.append((
        r.id, r.name, clean(r.description), clean(r.neighborhood_overview),
        r.property_type, r.room_type, int(r.accommodates), num(r.bedrooms), num(r.beds),
        r.bathrooms_text if isinstance(r.bathrooms_text, str) else None, json.dumps(amen, ensure_ascii=False),
        num(price), int(r.minimum_nights), int(r.maximum_nights),
        num(r.review_scores_rating), num(r.review_scores_accuracy), num(r.review_scores_cleanliness),
        num(r.review_scores_checkin), num(r.review_scores_communication), num(r.review_scores_location),
        num(r.review_scores_value), int(r.number_of_reviews), num(r.reviews_per_month),
        r.first_review if isinstance(r.first_review, str) else None, r.last_review if isinstance(r.last_review, str) else None,
        r.host_name if isinstance(r.host_name, str) else None, r.host_since if isinstance(r.host_since, str) else None,
        1 if r.host_is_superhost == "t" else 0, r.host_picture_url if isinstance(r.host_picture_url, str) else None,
        int(r.calculated_host_listings_count) if not pd.isna(r.calculated_host_listings_count) else None,
        r.neighbourhood_cleansed, r.picture_url, r.listing_url, int(r.availability_365),
    ))
db.executemany(f"INSERT INTO listing VALUES ({','.join('?' * 34)})", rows)
db.commit()
db.close()
print(f"{len(rows):,} listings -> {OUT} ({OUT.stat().st_size / 1e6:.1f} MB)")
