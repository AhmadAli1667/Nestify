# Nestify: Project Context

Semester AI project. **Team:** Ahmad Ali, Danyal Asfar, Ali Muhammad.

This file collects everything decided so far (from the Claude Code sessions on 2026-10-07 and 2026-10-08) so any teammate, or a new AI session, can pick the project up without re-reading the chat history.

---

## 1. What Nestify is

**An AI-powered nearby stay finder.** You give it one point that matters to you (an office, a venue, a hall). It returns stays (Airbnb-style places or hotel-like rooms) ranked by distance to that exact point, plus price fit and quality, and shows *why* each result ranked where it did.

**One-line pitch:** *Everyone ranks by region. Nestify ranks by the point that matters.*

### The problem
Finding a nearby stay today means doing the work yourself:
1. You search a **city** ("Islamabad hotels"), not the one address you care about.
2. You get a pile of results sorted by popularity or price, **not by distance** to your venue or office.
3. You **eyeball the map yourself**, guessing which pin is closest for every listing.

Nestify skips all three: you give one point, it gives you ranked distances.

### Who it's for (main scenario: AIESEC exchange)
An **AIESEC exchange participant** is placed with a host organization in Islamabad, a city they have never visited. They don't know the neighborhoods or landmarks. They know **exactly one thing: the host organization's office address**, because AIESEC gives it to them. They search or pin that address, set dates and budget, and get the closest, best-fit stays right away. This works the way InDrive shows you the nearest driver first.

It also works for anyone in the same position: a wedding guest pinned to the venue, a conference attendee pinned to the hall, a new hire pinned to the office.

> The scenario was changed on purpose. An earlier version used "a wedding in Islamabad", but it was dropped because an audience can't relate to someone else's private event, and it didn't answer "how would a stranger know what to pin?". The AIESEC case does: the person is *given* the address.

### Origin story (use this in the pitch)
Nestify started as **Plotify** (`github.com/AhmadAli1667/UI-Based-plotify`), a Qt/C++ app for buying and selling land plots with pin-anchored matching. It was rebuilt around InDrive's idea (*pin what matters, find what's nearest*) and pointed at stays instead of plots. The same engine generalizes to anything with a location and a budget: plots, parking, clinics, study rooms.

**Answering "Airbnb already exists":** Nestify isn't trying to be a booking platform. It's a matching engine that we demo on stays. Airbnb is a catalog you browse by city, and its own patents treat distance from a fixed point as secondary. Nestify makes the exact point the query and shows its ranking formula. Lead the pitch with the mechanism, not with "Airbnb-style app".

---

## 2. How it works (architecture)

```
User ── pin on map ─────────────┐
     ── search box (autocomplete)┼──► Geocoder ──► one (lat, lng) point
     ── chat message ── Groq LLM ┘        (Nominatim / Photon)
                         extracts {place, guests, budget, dates}
                                               │
                                               ▼
                     Filter listings (guests, budget, room type)
                                               │
                     Haversine distance to the point (KD-tree index)
                                               │
                     Score = distance + price fit + rating + quality score
                             (quality score from the trained logistic regression)
                                               │
                                               ▼
                     Top 4 results as cards (photo, distance, price, rating)
```

### Three ways in, one mechanism
- **Tap the map:** Leaflet.js + OpenStreetMap tiles (free, no API key).
- **Search by name:** Nominatim or Photon autocomplete (free, no signup) drops the pin for you. Use the `leaflet-control-geocoder` plugin. Nobody has to eyeball a city they don't know.
- **Say it in chat:** Groq extracts the place from a sentence, and the place is geocoded to the same kind of point.
- The pin is **kept**, not replaced by chat. Both entry points call the same geocoder: one mechanism with two front doors, not two separate features.

### The two AI components
| Piece | What it is | Where it runs |
|---|---|---|
| **Chatbot / NLP extraction** | Groq API (hosted Llama). Turns a sentence like *"AIESEC exchange, near the office, 1 month, 15k to 25k"* into structured `{location, guests, budget, dates}` | Groq's servers, free tier, nothing downloaded |
| **Ranking model** | Logistic regression (scikit-learn), trained by us. It never talks to the user; it outputs a 0 to 1 quality score that feeds the ranking | Our backend, CPU only, trains in under a second |

Groq extraction happens **live on every message**. Nothing is pre-saved, because every user words their request differently.

### Room type = Airbnb vs hotel
The dataset's `Room type` column (Entire place / Private room / Shared room) acts as the stay-type switch: solo travelers or couples can get private or shared rooms, while groups of about 5 or more only get "Entire place". This is a filter rule, not a separate dataset.

### Spatial index
A naive scan computes every distance (O(n)). A **KD-tree** (`scipy.spatial.KDTree`) cuts the lookup to roughly O(log n). Both are implemented and benchmarked (see §4).

---

## 3. Data

**Main dataset:** Kaggle *"Airbnb Listings in Pakistan"* by Ibtisam Khalid (mirrored on opendata.com.pk). File: `ml/airbnb_pakistan.csv`.
- 366 listings nationwide, **130 in Islamabad** (the largest city in the set). Cleaned subset: `ml/islamabad_clean.csv`.
- Fields: city, price per night (about $11 to $80), rating (3.33 to 5), guests (2 to 12), room type, response rate/time, **Super host** (Yes/No).
- **Caveats:** it's a 2023 snapshot, not live data, so don't call it real-time. It has **no latitude/longitude**, so listing coordinates in Islamabad have to be approximated or assigned for the distance step. No license is listed, so cite it as a source and don't claim we collected it.

**Rejected or secondary options (and why):**
- *Inside Airbnb:* real lat/lng, but no Pakistan coverage.
- *Expedia "Personalize Hotel Searches" (ICDM 2013):* the gold-standard learning-to-rank dataset with click/book labels, but it's hotels only, about 10M rows, and has no raw coordinates. Cite it in the write-up as the literature's reference.
- *Zameen.com Pakistan property dataset* (CC-BY, has real lat/lng): a possible future source of real Islamabad coordinates. This was the plan during the brief "pivot back to plots" discussion.
- *Synthetic listings:* only as padding if needed, and always labeled as synthetic.

---

## 4. Results so far (real numbers, from scripts in `ml/`)

### Ranking model: `ml/train_ranker.py` → `ml/training_results.json`
- **Model:** logistic regression. **Label:** Super host (Airbnb's own quality badge), 49 yes / 81 no.
- **Features:** price, rating, guests, response_rate, entire_place.
- 130 rows, 33 held out for testing.

| Metric | Value |
|---|---|
| Accuracy | **75.8%** |
| Baseline (always "No") | 63.6% → **+12.2 pts** |
| ROC AUC | 0.782 |
| Precision / Recall | 0.643 / 0.75 |

Learned weights: **rating +1.589** (dominant), response_rate +0.054, price −0.030, guests −0.030, entire_place −0.058, intercept −11.69.

### Spatial index benchmark: `ml/benchmark_kdtree.py` → `ml/kdtree_benchmark.json`
| Listings | Naive scan (ms) | KD-tree query (ms) | Speedup |
|---|---|---|---|
| 130 | 0.041 | 0.077 | 0.5x (slower) |
| 1,000 | 0.238 | 0.033 | 7.3x |
| 5,000 | 0.245 | 0.030 | 8.1x |
| 20,000 | 0.922 | 0.029 | 31.8x |
| 100,000 | 8.303 | 0.047 | **177.9x** |

At 130 listings the tree costs more to build than it saves. It only pays off as the listing count grows.

**Run them:**
```bash
cd ml
pip install pandas scikit-learn numpy scipy
python train_ranker.py
python benchmark_kdtree.py
```

---

## 5. The presentation: `docs/Nestify_Presentation.pptx`

11 slides, 16:9, built with pptxgenjs and edited afterwards in PowerPoint.

**Grading rubric it targets:**
- State of the Art in the problem domain: **30%**
- Finding the gaps (where you can improve): **30%**
- Novelty and presentation style: **40%**

**Style rules the team asked for:** Cambria for body text (not Calibri), Century Schoolbook headings on the research slides, large font sizes, **no em or en dashes anywhere**, a different PowerPoint transition on each slide, real photos and charts instead of generic "icon + box" layouts, and real numbers instead of placeholder headings. Ahmad edited the file by hand in PowerPoint, so **don't regenerate it from a script and overwrite those edits.**

| # | Slide | Content |
|---|---|---|
| 1 | **Title** | "Nestify: An AI-Powered Nearby Stay Finder", Pitch & Research Brief, team names |
| 2 | **01 · The Problem** | The 3-step "what happens today" walkthrough (search a city → pile of results → eyeball the map). Closing line: *"You give one point. It gives you the ranked distances."* |
| 3 | **02 · Who Is It For** | AIESEC exchange persona; "also works for" (wedding guest, conference attendee, new hire); "Where this came from" card (Plotify → InDrive idea) |
| 4 | **03 · State of the Art** | Comparison table: Airbnb/Booking.com vs academic POI systems vs LLM travel assistants vs Nestify, across ranking anchor, explainability, need for user history, and open data. Gap line: *"Everyone else optimizes around a region. Nobody makes the exact point the query."* |
| 5 | **04 · The Gaps** | (1) no arbitrary pinned point, (2) no explainability, (3) cold-start dependence on check-in history, (4) heavy, closed AI stacks |
| 6 | **05 · The Map and the Pinpoint** | Tap the map / search by name / say it in chat → one geocoded point |
| 7 | **06 · What the UI Will Look Like** | Phone mockup: search bar "Host Office, Blue Area, Islamabad", chat bubble "AIESEC exchange, near the office, 1 month, 15k to 25k", result cards with distance and price |
| 8 | **07 · The Model** | Logistic regression on 130 Islamabad listings, Super host label, features → `model.fit(X, y)`, **75.8% accuracy, +12.2 pts**, bar chart of learned weights (rating dominates at +1.59) |
| 9 | **08 · Core Algorithm** | Haversine + KD-tree benchmark line chart, 0.5x at 130 listings up to 177.9x at 100k |
| 10 | **09 · What Nestify Does Differently** | Hero card "76% real accuracy, 0.78 ROC AUC" + pin anchored / transparent / zero cold start, each tied back to a gap |
| 11 | **Closing** | Tagline, team, "Real, as of this presentation" sources box |

**Sources cited in the deck:** Airbnb location relevance patent US10303725B2; Booking.com "How we work"; POI recommendation surveys arXiv 2410.02191, 2308.07426, 2011.10187; OpenAI/Booking.com AI Trip Planner case study; Kaggle "Airbnb Listings in Pakistan" (Ibtisam Khalid).

**Other docs:** `docs/Nestify_Pitch.docx` is the original 10-section pitch document from 2026-10-07. It's older: it predates the trained model, the Pakistan dataset, and the AIESEC scenario.

---

## 6. Honest weak spots (be ready for these in Q&A)

- **"Where's the AI?"** The answer is the Groq NLP extraction plus a trained logistic regression. It's small, but every part can be explained on a whiteboard. Don't oversell it as deep learning or fine-tuning.
- **The model predicts Super host status, which is a proxy for quality, not for booking behavior.** Learning-to-rank on real choice data would be the stronger version. The planned upgrade is a pairwise ranker evaluated with NDCG.
- **The dataset has no coordinates**, so distances in the demo use approximated locations.
- **Tension with our own Gaps slide:** we criticize LLM chat search but also use a chatbot. The defense is that ours is lightweight and open, and the ranking stays deterministic and explainable underneath.
- **Scope** for a three-person semester project: map UI + chat + geocoding + backend ranking + model. Keep the demo to one city (Islamabad).

---

## 7. Decisions log

- Domain: **Airbnb-style stays, locked in.** Plots, investment advising, and movie recommendations were each considered and rejected; please don't reopen this.
- Pin + chat both stay. Chat is geocoded to a point, and the same ranking engine runs underneath.
- Model: logistic regression on real Pakistani data, not synthetic travelers, and no GPU needed.
- Demo city: Islamabad.
- Canva and Figma connectors were looked at but **not authorized**. They aren't needed for now.

## 8. Next steps (not started)

1. Backend (e.g. FastAPI): listings API, filter + haversine + KD-tree + model score → top 4.
2. Groq integration: prompt or function-call that returns `{location, guests, budget_min, budget_max, dates}`.
3. Frontend: Leaflet map + `leaflet-control-geocoder` (Nominatim/Photon) + chat panel + 4 result cards.
4. Assign approximate coordinates to the Islamabad listings, or join with the Zameen dataset for real lat/lng.
5. Optional upgrade: pairwise learning-to-rank + NDCG evaluation.
6. A friend's previous-year AI project repo was going to be shared to calibrate scope. That hasn't happened yet.

## 9. Repo layout

```
Nestify/
├── PROJECT_CONTEXT.md          ← this file
├── docs/
│   ├── Nestify_Presentation.pptx   (final 11-slide deck)
│   └── Nestify_Pitch.docx          (original pitch doc, outdated)
└── ml/
    ├── airbnb_pakistan.csv         (raw dataset, 366 rows)
    ├── islamabad_clean.csv         (130 Islamabad rows)
    ├── train_ranker.py             → training_results.json
    └── benchmark_kdtree.py         → kdtree_benchmark.json
```
