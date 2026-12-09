"""
Istanbul quality model: "is this a place people actually book?"

Data:  Inside Airbnb, Istanbul snapshot 2026-09-25 (ml/data/istanbul/listings.csv.gz)
Label: 1 if the listing is in the top 25% of estimated booked nights over the
       last 12 months (estimated_occupancy_l365d), among established listings.
Inputs: only things a traveller can see before booking. Review counts,
       availability and occupancy are left out because they leak the answer.

Trains two models on the same split and writes ml/training_results_istanbul.json:
  - logistic regression (main, explainable: one weight per input)
  - gradient-boosted trees (comparison: usually a bit more accurate)
"""
import sys, io, json, math
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.metrics import accuracy_score, roc_auc_score, precision_score, recall_score, f1_score

HERE = Path(__file__).parent
SRC = HERE / "data" / "istanbul" / "listings.csv.gz"
OUT = HERE / "training_results_istanbul.json"
TAKSIM = (41.0370, 28.9850)  # city-centre reference point for "distance to centre"


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, [lat1, lon1, lat2, lon2])
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(a))


df = pd.read_csv(SRC, low_memory=False)
n_raw = len(df)

# ---------- cleaning ----------
df["price_try"] = pd.to_numeric(df["price"].astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce")
df["scraped"] = pd.to_datetime(df["last_scraped"], errors="coerce")
df["first_rev"] = pd.to_datetime(df["first_review"], errors="coerce")

# Established listings only: first review at least a year before the snapshot,
# so a low booked-nights count means "not popular", not "brand new".
est = df[(df["first_rev"].notna()) & ((df["scraped"] - df["first_rev"]).dt.days >= 365)].copy()
n_established = len(est)

# Plausible nightly prices (drops placeholders like ₺78 and ₺4.9M)
est = est[est["price_try"].between(300, 60000)]

# ---------- features (visible before booking) ----------
est["log_price"] = np.log(est["price_try"])
est["rating"] = est["review_scores_rating"]
est["cleanliness"] = est["review_scores_cleanliness"]
est["location_score"] = est["review_scores_location"]
est["value_score"] = est["review_scores_value"]
est["guests"] = est["accommodates"]
est["bedrooms_n"] = est["bedrooms"]
est["entire_place"] = (est["room_type"] == "Entire home/apt").astype(int)
est["hotel_room"] = (est["room_type"] == "Hotel room").astype(int)
est["amenities_count"] = est["amenities"].fillna("[]").map(lambda s: len(json.loads(s)) if s.startswith("[") else 0)
est["superhost"] = (est["host_is_superhost"] == "t").astype(int)
est["log_min_nights"] = np.log1p(est["minimum_nights"].clip(upper=365))
est["km_to_centre"] = haversine_km(est["latitude"], est["longitude"], *TAKSIM)

FEATURES = ["log_price", "rating", "cleanliness", "location_score", "value_score", "guests",
            "bedrooms_n", "entire_place", "hotel_room", "amenities_count",
            "superhost", "log_min_nights", "km_to_centre"]
# Not used: host_response_rate and instant_bookable are empty in this snapshot.

est = est.dropna(subset=["rating", "cleanliness", "location_score", "value_score", "guests"])
# Fill the few remaining gaps with medians
for c in ["bedrooms_n"]:
    est[c] = est[c].fillna(est[c].median())

# ---------- label ----------
occ = est["estimated_occupancy_l365d"]
threshold = float(occ.quantile(0.75))
est["popular"] = (occ >= threshold).astype(int) if threshold > 0 else (occ > 0).astype(int)

X = est[FEATURES].values
y = est["popular"].values
print(f"Raw listings: {n_raw:,}  ·  established (1y+ of reviews): {n_established:,}  ·  used: {len(est):,}")
print(f"Popular = top 25% by booked nights → threshold {threshold:.0f} nights; {int(y.sum()):,} popular / {int(len(y)-y.sum()):,} not")

X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.25, random_state=42, stratify=y)
baseline = max(y_te.mean(), 1 - y_te.mean())


def evaluate(name, model):
    model.fit(X_tr, y_tr)
    proba = model.predict_proba(X_te)[:, 1]
    pred = (proba >= 0.5).astype(int)
    m = {
        "accuracy": round(accuracy_score(y_te, pred), 3),
        "roc_auc": round(roc_auc_score(y_te, proba), 3),
        "precision": round(precision_score(y_te, pred, zero_division=0), 3),
        "recall": round(recall_score(y_te, pred, zero_division=0), 3),
        "f1": round(f1_score(y_te, pred, zero_division=0), 3),
    }
    print(f"\n{name}")
    for k, v in m.items():
        print(f"  {k:10s} {v:.3f}")
    return m


logreg = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000))
lr_metrics = evaluate("Logistic regression", logreg)
coefs = logreg[-1].coef_[0]
lr_weights = {f: round(float(c), 3) for f, c in sorted(zip(FEATURES, coefs), key=lambda t: -abs(t[1]))}
print("  weights (per 1 std-dev change, sorted by size):")
for f, c in lr_weights.items():
    print(f"    {f:16s} {c:+.3f}")

gbt = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=31, random_state=42)
gbt_metrics = evaluate("Gradient-boosted trees", gbt)
imp = permutation_importance(gbt, X_te, y_te, scoring="roc_auc", n_repeats=5, random_state=42)
gbt_importance = {f: round(float(v), 4) for f, v in sorted(zip(FEATURES, imp.importances_mean), key=lambda t: -t[1])}
print("  importance (drop in ROC-AUC when the input is shuffled):")
for f, v in gbt_importance.items():
    print(f"    {f:16s} {v:.4f}")

print(f"\nMajority-class baseline accuracy: {baseline:.3f}")

result = {
    "dataset": "Inside Airbnb Istanbul, snapshot 2026-09-25",
    "rows_raw": n_raw,
    "rows_established": n_established,
    "rows_used": int(len(est)),
    "label": "top 25% by estimated_occupancy_l365d",
    "label_threshold_nights": threshold,
    "popular": int(y.sum()),
    "not_popular": int(len(y) - y.sum()),
    "test_size": int(len(y_te)),
    "baseline_accuracy": round(float(baseline), 3),
    "features": FEATURES,
    "logistic_regression": {**lr_metrics, "weights_standardized": lr_weights},
    "gradient_boosted_trees": {**gbt_metrics, "permutation_importance_auc": gbt_importance},
}
OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
print(f"\nSaved {OUT.name}")
