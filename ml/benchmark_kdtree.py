import sys, io, json, time
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import numpy as np
from scipy.spatial import KDTree

R = 6371.0  # earth radius km

def haversine(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, [lat1, lon1, lat2, lon2])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    a = np.sin(dlat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
    return 2 * R * np.arcsin(np.sqrt(a))

def naive_nearest(points, query, k=10):
    d = haversine(points[:, 0], points[:, 1], query[0], query[1])
    idx = np.argsort(d)[:k]
    return idx, d[idx]

# Islamabad bounding box, roughly
lat_range = (33.55, 33.75)
lon_range = (72.90, 73.20)

sizes = [130, 1000, 5000, 20000, 100000]
results = []
rng = np.random.default_rng(42)

for n in sizes:
    pts = np.column_stack([
        rng.uniform(*lat_range, n),
        rng.uniform(*lon_range, n),
    ])
    query = (33.6844, 73.0479)  # central Islamabad

    # naive linear scan, averaged over a few runs
    t0 = time.perf_counter()
    for _ in range(5):
        naive_nearest(pts, query, k=10)
    naive_ms = (time.perf_counter() - t0) / 5 * 1000

    # KD-tree: build once, query many times (build cost amortizes in a real server)
    t0 = time.perf_counter()
    tree = KDTree(pts)
    build_ms = (time.perf_counter() - t0) * 1000

    t0 = time.perf_counter()
    for _ in range(5):
        tree.query(query, k=10)
    query_ms = (time.perf_counter() - t0) / 5 * 1000

    results.append({
        "n": n,
        "naive_ms": round(naive_ms, 4),
        "kdtree_build_ms": round(build_ms, 4),
        "kdtree_query_ms": round(query_ms, 4),
        "speedup_query_only": round(naive_ms / max(query_ms, 1e-6), 1),
    })
    print(f"n={n:>7,}  naive={naive_ms:9.4f} ms   kdtree build={build_ms:8.4f} ms  query={query_ms:9.5f} ms   speedup={naive_ms/max(query_ms,1e-6):8.1f}x")

with open("kdtree_benchmark.json", "w") as f:
    json.dump(results, f, indent=2)
print()
print("Saved kdtree_benchmark.json")
