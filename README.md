# Nestify

**Find an Airbnb stay in Istanbul close to where you'll work or study.**

- Live site: https://nestify-jldy.onrender.com
- Video: https://youtu.be/vKrCb6rRCNQ
- Team: Ahmad Ali (547376) and Danyal Asfar (552124), BSCS 15D. Course: Artificial Intelligence, Dr. Sohail Iqbal.

## Problem

Interns and exchange students moving to Istanbul know one thing: the address of their office or campus. They don't know the neighbourhoods. Airbnb and Booking.com rank by city, price or "distance from centre", not by distance to *your* point. They also don't tell you which listings people actually book and which ones sit empty.

Nestify asks a few questions in a chat, then ranks real listings by how close they are to your point, how well they fit your budget, and how likely they are to be a place people book.

## AI techniques

| Part | Technique | Why |
|---|---|---|
| Booking score | **Supervised classification**: gradient-boosted decision trees (`HistGradientBoostingClassifier`) | Mixed numeric and yes/no features with non-linear effects (price, minimum nights). It beat logistic regression on every metric. |
| Chat assistant (Nesto) | **NLP with a large language model** (Groq API), plus a rule-based dialogue manager as a fallback | Turns free text ("me and my gf, 3 months near Beşiktaş, ~900 dollars a month") into structured search inputs. The server validates every value. |
| Search | **Nearest-neighbour search** with a k-d tree, then a weighted score | `match = 0.55 × closeness + 0.15 × price fit + 0.30 × booking score` |

## Data

- **Inside Airbnb, Istanbul, 25 September 2026 snapshot** (http://insideairbnb.com, licence CC BY 4.0): 27,232 listings.
- **Cleaning:** dropped listings with no price (2,679), unrealistic prices outside ₺300–60,000 (177), and never-reviewed listings (8,196), because their review scores are model inputs. **16,180 listings** are served on the site.
- **Training set:** listings with at least one year of reviews and complete scores: **12,149 rows**, 13 features (log price, rating, cleanliness, location, value, guests, bedrooms, entire place, hotel room, amenities count, superhost, log minimum nights, km to centre).
- **Label:** "popular" means the top 25% by Inside Airbnb's `estimated_occupancy_l365d` (130 or more nights a year). That figure is an estimate built from review counts, not real booking data.
- **Other data:** metro, tram, rail and ferry stops and nearby places from OpenStreetMap (Overpass API, ODbL).

## Results

Stratified 75/25 train/test split, test set of 3,038 listings (`ml/training_results_istanbul.json`):

| Model | Accuracy | ROC-AUC | Precision | Recall |
|---|---|---|---|---|
| Baseline: always "not popular" | 0.749 | 0.500 | n/a | 0.000 |
| Logistic regression | 0.756 | 0.779 | 0.530 | 0.256 |
| **Gradient-boosted trees (used)** | **0.821** | **0.878** | **0.685** | **0.533** |

The most important features (permutation importance) are the value-for-money score, the overall rating and minimum nights. On 20,000 points, a k-d tree lookup is 31.8× faster than a naive scan (`ml/kdtree_benchmark.json`).

## Successes, failures and limitations

- **Works well:** natural chat that accepts "I don't know" and suggests budgets from real local prices; shareable shortlist links; real photos, map layers and Street View.
- **Fails:** cities outside Istanbul (no data, so no search runs); impossible requests (for example 8 guests, a whole flat in Bebek, ₺300 a night) return zero listings.
- **Limitations:**
  - The booking label is estimated from reviews.
  - Recall is only 0.53.
  - New listings without reviews aren't ranked.
  - Prices are a September 2026 snapshot with no live availability.
  - The language model can sound confident about things it doesn't know.
  - The free host sleeps and takes about a minute to wake.
- **Possible improvements:** live prices, commute time instead of straight-line distance, more cities, and showing new listings as "not yet rated".

## Run it

Requires Python 3.12+.

```bash
git clone https://github.com/AhmadAli1667/Nestify.git
cd Nestify
pip install -r requirements.txt
cd backend
copy .env.example .env        # optional: add GROQ_API_KEY  (macOS/Linux: cp)
python -m uvicorn app.main:app
```

Open http://127.0.0.1:8000. Without a key, the chat still works through the built-in rule-based dialogue manager.

**Terminal demo** (from the repo root, with the server running or against the live site):

```bash
python docs/demo.py model    # model results vs baseline
python docs/demo.py good     # chat → search → ranked shortlist
python docs/demo.py bad      # a city outside Istanbul: no search possible
# local server: set NESTIFY_URL=http://127.0.0.1:8000
```

**Retrain the model:**
1. Download `listings.csv.gz` for Istanbul from Inside Airbnb into `ml/data/istanbul/`.
2. Run `python ml/train_istanbul.py`.
3. Run `python ml/export_scores.py` and `python ml/export_details.py`.

## Deploy (Render, free)

1. Open https://render.com/deploy?repo=https://github.com/AhmadAli1667/Nestify and sign in with GitHub.
2. Paste `GROQ_API_KEY` when asked (optional), then **Apply**. Render builds from `render.yaml`.

A `Dockerfile` is included for other hosts.

## Code map

| Part | Where | What it does |
|---|---|---|
| Website | `frontend/` | Chat start page, shortlist page (cards left, Leaflet map right), floating chat to refine |
| API | `backend/app/main.py` | `/api/chat`, `/api/search`, `/api/listing/{id}`, `/api/find`, `/api/nearby` |
| Chat | `backend/app/intake.py` | Groq, then rules; collects place, stay length, guests, place type and budget |
| Ranking | `backend/app/ranking.py` | k-d tree search and the 55 / 15 / 30 match score |
| Model | `ml/train_istanbul.py` | Training, baseline comparison and metrics |
| Data export | `ml/export_scores.py`, `ml/export_details.py` | Scores and details for every rated listing, saved to `backend/data/` |
| Stations | `ml/fetch_stations.py` | Transit stops, saved to `backend/data/stations.json` |

## Team contributions

| Member | Contributions |
|---|---|
| Ahmad Ali (547376) | Backend API, chat assistant and dialogue manager, website and map, deployment, demo |
| Danyal Asfar (552124) | Data cleaning, model training and evaluation, ranking design, deployment, testing, limitations and analysis |

Both members worked on the report, slides and video, and understand the whole system.

## Sources and acknowledgements

- **Data:** Inside Airbnb (CC BY 4.0); OpenStreetMap contributors (ODbL) via Overpass and Nominatim.
- **Libraries:**
  - scikit-learn (Pedregosa et al., JMLR 2011), NumPy, pandas
  - FastAPI, Uvicorn, httpx
  - Groq Python SDK
  - Leaflet
- **Maps and imagery:** Esri World Imagery, OpenStreetMap tiles, Google Street View embed.
- **Images and animations:** listing photos from Airbnb listing pages (linked back to each listing), area photos from Wikimedia Commons, animations from LottieFiles (`frontend/lottie/CREDITS.md`).
- **Our own work:** all code in this repository, the feature engineering, the labelling, the ranking formula, the chat prompts and the dialogue manager.

## License

MIT, see `LICENSE`. The data keeps its own licences (CC BY 4.0 for Inside Airbnb, ODbL for OpenStreetMap).
