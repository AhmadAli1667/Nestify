"""
Score every Istanbul listing with the gradient-boosted "popular" model and
write a compact file the frontend can load.

Training is the same as train_istanbul.py (established listings, top-25% label).
When scoring, the minimum-stay input is fixed to a 30-night stay for every
listing, so long minimum stays don't count against month-long visitors.

Usage:  python -E ml/export_scores.py [out_dir]   (default: backend/data)
Writes: <out_dir>/listings.json  rows [lat, lon, price, rating|null, reviews,
        guests, bedrooms, roomcode, score(0-100)|null, min_nights, superhost,
        neighbourhood, name, listing_id, picture_url]
        Only listings with ratings are written (the unrated ones can't be scored).
        <out_dir>/districts.json  simplified district outlines
"""
import sys, json
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

HERE = Path(__file__).parent
SRC = HERE / "data" / "istanbul" / "listings.csv.gz"
GEO = HERE / "data" / "istanbul" / "neighbourhoods.geojson"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent / "backend" / "data"
OUT.mkdir(parents=True, exist_ok=True)
TAKSIM = (41.0370, 28.9850)
FEATURES = ["log_price", "rating", "cleanliness", "location_score", "value_score", "guests",
            "bedrooms_n", "entire_place", "hotel_room", "amenities_count",
            "superhost", "log_min_nights", "km_to_centre"]


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, [lat1, lon1, lat2, lon2])
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(a))


df = pd.read_csv(SRC, low_memory=False)
df["price_try"] = pd.to_numeric(df["price"].astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce")
df = df[df["price_try"].between(300, 60000)].copy()
df["log_price"] = np.log(df["price_try"])
df["rating"] = df["review_scores_rating"]
df["cleanliness"] = df["review_scores_cleanliness"]
df["location_score"] = df["review_scores_location"]
df["value_score"] = df["review_scores_value"]
df["guests"] = df["accommodates"]
df["bedrooms_n"] = df["bedrooms"].fillna(df["bedrooms"].median())
df["entire_place"] = (df["room_type"] == "Entire home/apt").astype(int)
df["hotel_room"] = (df["room_type"] == "Hotel room").astype(int)
df["amenities_count"] = df["amenities"].fillna("[]").map(lambda s: len(json.loads(s)) if s.startswith("[") else 0)
df["superhost"] = (df["host_is_superhost"] == "t").astype(int)
df["log_min_nights"] = np.log1p(df["minimum_nights"].clip(upper=365))
df["km_to_centre"] = haversine_km(df["latitude"], df["longitude"], *TAKSIM)

# ---- train (same rules as train_istanbul.py) ----
scraped = pd.to_datetime(df["last_scraped"], errors="coerce")
first = pd.to_datetime(df["first_review"], errors="coerce")
est = df[first.notna() & ((scraped - first).dt.days >= 365)]
est = est.dropna(subset=["rating", "cleanliness", "location_score", "value_score", "guests"])
occ = est["estimated_occupancy_l365d"]
y = (occ >= occ.quantile(0.75)).astype(int).values
gbt = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=31, random_state=42)
gbt.fit(est[FEATURES].values, y)

# ---- score everything that has ratings, as a 30-night stay ----
scorable = df.dropna(subset=["rating", "cleanliness", "location_score", "value_score", "guests"]).copy()
scorable["log_min_nights"] = np.log1p(30)
p = gbt.predict_proba(scorable[FEATURES].values)[:, 1]
# Percentile rank so the score reads as "better than X% of rated listings"
df["score"] = np.nan
df.loc[scorable.index, "score"] = pd.Series(p, index=scorable.index).rank(pct=True) * 100

ROOM = {"Entire home/apt": 0, "Private room": 1, "Hotel room": 2, "Shared room": 3}
rows = []
for r in df[df["score"].notna()].itertuples():
    rows.append([
        round(r.latitude, 5), round(r.longitude, 5), int(r.price_try),
        None if pd.isna(r.rating) else round(float(r.rating), 2),
        int(r.number_of_reviews), int(r.guests) if not pd.isna(r.guests) else 1,
        int(r.bedrooms_n), ROOM.get(r.room_type, 1),
        None if pd.isna(r.score) else int(round(r.score)),
        int(r.minimum_nights), int(r.superhost),
        str(r.neighbourhood_cleansed), str(r.name)[:70], str(r.id),
        r.picture_url if isinstance(r.picture_url, str) else None,
    ])
(OUT / "listings.json").write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(f"listings: {len(rows):,} rows, {int(df['score'].notna().sum()):,} scored")

# ---- districts: round coords, drop near-duplicate points ----
geo = json.loads(GEO.read_text(encoding="utf-8"))
districts = []
for f in geo["features"]:
    g = f["geometry"]
    polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
    rings = []
    for poly in polys:
        ring = poly[0]
        out, last = [], None
        for lon, lat in ring:
            pt = (round(lat, 4), round(lon, 4))
            if last is None or abs(pt[0] - last[0]) + abs(pt[1] - last[1]) > 0.0012:
                out.append(pt); last = pt
        if len(out) >= 4:
            rings.append(out)
    districts.append({"n": f["properties"]["neighbourhood"], "r": rings})
(OUT / "districts.json").write_text(json.dumps(districts, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(f"districts: {len(districts)}")
