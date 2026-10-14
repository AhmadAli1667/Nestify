import sys, io, json
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import pandas as pd
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, roc_auc_score, precision_score, recall_score

df = pd.read_csv("airbnb_pakistan.csv").dropna(subset=["City"])
isb = df[df["City"].str.contains("Islamabad", na=False)].copy()

isb["price"] = pd.to_numeric(isb["Price Per Night"].astype(str).str.replace(r"[^0-9.]", "", regex=True), errors="coerce")
isb["response_rate"] = pd.to_numeric(isb["Response rate"].astype(str).str.replace("%", ""), errors="coerce")
isb["rating"] = pd.to_numeric(isb["Rating"], errors="coerce")
isb["guests"] = pd.to_numeric(isb["Guests"], errors="coerce")
isb["entire_place"] = (isb["Room type"].astype(str).str.strip() == "Entire place").astype(int)
isb["super_host"] = (isb["Super host"] == "Yes").astype(int)

isb = isb.dropna(subset=["price", "response_rate", "rating", "guests", "super_host"])

features = ["price", "rating", "guests", "response_rate", "entire_place"]
X = isb[features].values
y = isb["super_host"].values

print(f"Usable rows after cleaning: {len(isb)}")
print(f"Super host balance: {int(y.sum())} yes / {int(len(y)-y.sum())} no")

X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.25, random_state=42, stratify=y)

model = LogisticRegression(max_iter=1000)
model.fit(X_train, y_train)

pred = model.predict(X_test)
proba = model.predict_proba(X_test)[:, 1]

acc = accuracy_score(y_test, pred)
auc = roc_auc_score(y_test, proba)
prec = precision_score(y_test, pred, zero_division=0)
rec = recall_score(y_test, pred, zero_division=0)

print()
print(f"Test set size: {len(y_test)}")
print(f"Accuracy:  {acc:.3f}")
print(f"ROC AUC:   {auc:.3f}")
print(f"Precision: {prec:.3f}")
print(f"Recall:    {rec:.3f}")
print()
print("Learned weights (standardized by feature, raw coef_):")
for f, c in zip(features, model.coef_[0]):
    print(f"  {f:16s} {c:+.4f}")
print(f"  {'intercept':16s} {model.intercept_[0]:+.4f}")

# Baseline: majority-class predictor, to show the model beats doing nothing
baseline_acc = max(y_test.mean(), 1 - y_test.mean())
print()
print(f"Majority-class baseline accuracy: {baseline_acc:.3f}")
print(f"Model lift over baseline: {acc - baseline_acc:+.3f}")

result = {
    "rows_used": len(isb),
    "super_host_yes": int(y.sum()),
    "super_host_no": int(len(y) - y.sum()),
    "test_size": len(y_test),
    "accuracy": round(acc, 3),
    "roc_auc": round(auc, 3),
    "precision": round(prec, 3),
    "recall": round(rec, 3),
    "baseline_accuracy": round(baseline_acc, 3),
    "weights": {f: round(float(c), 4) for f, c in zip(features, model.coef_[0])},
    "intercept": round(float(model.intercept_[0]), 4),
}
with open("training_results.json", "w") as f:
    json.dump(result, f, indent=2)
print()
print("Saved training_results.json")
