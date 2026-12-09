# Nestify

Find an Airbnb stay in Istanbul close to where you'll work or study.

1. **Chat** with Nesto: where you'll be every day, for how long, how many people, what kind of place and your budget (it suggests one from real prices if you're not sure).
2. Nesto builds your **custom shortlist** and gives you a **link** (`/s/…`).
3. The link opens the shortlist: **listings on the left, map on the right**, with the top 3 highly suggested. Change anything with the chat bubble; the link updates.

## Run it

```bash
cd backend
pip install -r requirements.txt
copy .env.example .env        # optional: add ANTHROPIC_API_KEY and/or GROQ_API_KEY
python -m uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000

Without any keys the chat still works through a built-in rule-based parser. With keys it uses Claude first, Groq if Claude fails, then the parser.

## Deploy (Render, free)

1. Open https://render.com/deploy?repo=https://github.com/AhmadAli1667/Nestify and sign in with GitHub.
2. Paste `ANTHROPIC_API_KEY` / `GROQ_API_KEY` when asked (both optional), then **Apply**.
3. Render builds from `render.yaml` and gives you a `https://nestify-….onrender.com` address.

The free plan sleeps after 15 minutes without visitors; the first visit after that takes about a minute. A `Dockerfile` is included for any other host.

## How it fits together

| Part | Where | What it does |
|---|---|---|
| Website | `frontend/` | Chat start page, shortlist page (cards left, Leaflet map right), floating chat to refine |
| Shortlist links | `frontend/app.js` | `/s/<code>`: the code holds the whole search, so links work without a database |
| API | `backend/app/main.py` | `/api/chat`, `/api/search`, `/api/listing/{id}`, `/api/find`, `/api/nearby` |
| Chat intake | `backend/app/intake.py` | Claude → Groq → rules; asks only for place, stay length, guests, place type, budget |
| Ranking | `backend/app/ranking.py` | 55% closeness + 15% under budget + 30% booking score |
| Photos | `backend/app/photos.py` | Listing galleries, cached on the server |
| Nearby | `backend/app/nearby.py` | Groceries, cafés, pharmacies, gyms, parks around the pin (OpenStreetMap) |
| Storage | `backend/app/store_db.py` | SQLite: listing details (read-only) and saved chats |
| Model | `ml/train_istanbul.py` | Gradient-boosted trees, AUC 0.878: is this a place people actually book? |
| Data export | `ml/export_scores.py`, `ml/export_details.py` | Scores and details for every rated listing → `backend/data/` |
| Stations | `ml/fetch_stations.py` | Metro, tram, rail and ferry stops → `backend/data/stations.json` |

## Rebuilding the data

1. Download `listings.csv.gz` and `neighbourhoods.geojson` for Istanbul from Inside Airbnb into `ml/data/istanbul/`.
2. `python ml/export_scores.py` and `python ml/export_details.py`
3. `python ml/fetch_stations.py` (the public Overpass server is sometimes busy; it retries)

Data: Inside Airbnb (Istanbul, 25 Sep 2026, CC BY 4.0). Map tiles: Esri, OpenStreetMap. Places and stations: © OpenStreetMap contributors. Animations: LottieFiles (see `frontend/lottie/CREDITS.md`).

Team: Ahmad Ali, Danyal Asfar.
