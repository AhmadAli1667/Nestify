"""Terminal demo for the project video: one case that works and one that doesn't.

    python docs/demo.py good     # chat -> search -> ranked shortlist
    python docs/demo.py bad      # a city outside our data (Lahore): no search possible
    python docs/demo.py bad2     # an impossible request: tiny budget, big group, whole flat
    python docs/demo.py model    # the trained model's test-set results

Talks to the live site by default; set NESTIFY_URL=http://127.0.0.1:8000 for a local server.
"""
import json, os, sys, urllib.request

BASE = os.environ.get("NESTIFY_URL", "https://nestify-jldy.onrender.com")


def post(path, body):
    req = urllib.request.Request(BASE + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def chat(lines):
    msgs, known, r = [], {}, {}
    for line in lines:
        msgs.append({"role": "user", "content": line})
        r = post("/api/chat", {"messages": msgs, "known": known})
        known = r["params"]
        msgs.append({"role": "assistant", "content": r["reply"]})
        print(f"\nGuest: {line}\nNesto: {r['reply']}")
        if r.get("done"):
            break
    print("\nExtracted search:", {k: known.get(k) for k in ("place", "nights", "guests", "room", "budget")})
    return known


def search(p):
    body = {k: p[k] for k in ("lat", "lng", "budget", "guests", "nights", "room")}
    r = post("/api/search", body)
    rows = r.get("results") or []
    print(f"\n{len(rows)} listings returned (match = 55% closeness + 15% price fit + 30% booking model)")
    for i, x in enumerate(rows[:5], 1):
        print(f"  {i}. {x['name'][:38]:38}  ₺{x['price']:>6,}/night  {x['distance_m'] / 1000:4.1f} km  "
              f"booking {x['parts']['booking']:.2f}  match {x['match']}%")
    return rows


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "good"
    if which == "good":
        p = chat(["Hi! I'm starting an internship in Levent next month",
                  "about 3 months, just me",
                  "private room is fine, around 2500 lira a night"])
        search(p)
    elif which == "bad":
        p = chat(["I need an Airbnb in Lahore near my university for 2 months, just me, around 5000 rupees a night"])
        if not p.get("lat"):
            print("No location in Istanbul -> no search was run.")
    elif which == "bad2":
        p = chat(["We are 8 friends, whole apartment in Bebek for a month, max 300 lira a night"])
        if p.get("lat"):
            search(p)
    elif which == "model":
        res = json.load(open(os.path.join(os.path.dirname(__file__), "..", "ml", "training_results_istanbul.json")))
        print(f"Rows used: {res['rows_used']:,} of {res['rows_raw']:,}   test set: {res['test_size']:,}")
        print(f"Baseline (always 'not popular'): accuracy {res['baseline_accuracy']}")
        for name in ("logistic_regression", "gradient_boosted_trees"):
            m = res[name]
            print(f"{name:24} acc {m['accuracy']}  AUC {m['roc_auc']}  precision {m['precision']}  recall {m['recall']}")
