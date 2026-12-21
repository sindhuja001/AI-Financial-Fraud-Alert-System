"""Train the fraud classifier + Isolation Forest and save them with Joblib.

Usage (from the project root):
    python scripts/train_model.py --demo                      # synthetic demo data
    python scripts/train_model.py --data data/PaySim.csv      # real PaySim CSV from Kaggle

Steps: load -> clean -> time-aware split (train/val/test) -> fit models on TRAIN only ->
pick best model by validation PR-AUC -> choose decision threshold on VALIDATION ->
report metrics on TEST -> save.
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, confusion_matrix, f1_score,
                             precision_recall_curve, precision_score, recall_score,
                             roc_auc_score)
from sklearn.pipeline import Pipeline

from backend.config import RULES, SCORING
from backend.services.analysis import analyze_records
from backend.services.features import RAW_FEATURES, TX_TYPES, build_preprocessor, records_to_frame
from backend.services.fraud_detection import ModelService
from scripts.demo_data import generate_demo_transactions

REQUIRED_COLUMNS = RAW_FEATURES + ["isFraud"]


# ------------------------------------------------------------------ data
def load_dataset(path):
    """Read the CSV, check columns, drop duplicates and rows with missing values."""
    df = pd.read_csv(path)
    return clean_dataset(df)


def clean_dataset(df):
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Dataset is missing columns: {missing}")
    before = len(df)
    df = df.drop_duplicates()
    df = df.dropna(subset=REQUIRED_COLUMNS)
    df = df[df["type"].isin(TX_TYPES)]
    print(f"[data] rows: {before:,} -> {len(df):,} after removing duplicates/missing/unknown types")
    fraud_rate = df["isFraud"].mean()
    print(f"[data] fraud rate: {fraud_rate:.4%}  (heavily imbalanced -> accuracy alone is useless)")
    return df.reset_index(drop=True)


def time_split(df, train_frac=0.70, val_frac=0.15):
    """Split by `step` (time) so we never train on the future and test on the past."""
    steps = np.sort(df["step"].unique())
    t_cut = steps[int(len(steps) * train_frac)]
    v_cut = steps[min(int(len(steps) * (train_frac + val_frac)), len(steps) - 1)]
    train, val, test = df[df.step < t_cut], df[(df.step >= t_cut) & (df.step < v_cut)], df[df.step >= v_cut]
    for name, part in (("train", train), ("validation", val), ("test", test)):
        if part["isFraud"].nunique() < 2:
            raise ValueError(f"The {name} split has only one class; use more data.")
    return train, val, test


# ------------------------------------------------------------------ metrics
def evaluate(y_true, proba, threshold=0.5):
    pred = (proba >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, pred, labels=[0, 1]).ravel()
    return {
        "precision": round(float(precision_score(y_true, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, pred, zero_division=0)), 4),
        "pr_auc": round(float(average_precision_score(y_true, proba)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, proba)), 4),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "threshold": round(float(threshold), 4),
    }


def best_f1_threshold(y_true, proba):
    prec, rec, thr = precision_recall_curve(y_true, proba)
    f1 = 2 * prec[:-1] * rec[:-1] / np.clip(prec[:-1] + rec[:-1], 1e-12, None)
    return float(thr[int(np.argmax(f1))]) if len(thr) else 0.5


def candidate_models(seed):
    models = {
        "logistic_regression": LogisticRegression(max_iter=1000, class_weight="balanced"),
        "random_forest": RandomForestClassifier(
            n_estimators=120, min_samples_leaf=3, max_depth=16, n_jobs=-1,
            class_weight="balanced_subsample", random_state=seed),
    }
    try:  # optional
        from xgboost import XGBClassifier
        models["xgboost"] = XGBClassifier(n_estimators=200, max_depth=6, learning_rate=0.1,
                                          eval_metric="logloss", n_jobs=-1, random_state=seed)
    except ImportError:
        print("[train] xgboost not installed - skipping (optional)")
    return models


# ------------------------------------------------------------------ training
def train(data_path=None, demo=False, out_dir=None, n_demo=60000, max_train_rows=400_000, seed=42):
    out_dir = Path(out_dir or ROOT / "models")
    out_dir.mkdir(parents=True, exist_ok=True)

    if demo:
        print(f"[data] DEMO MODE: generating {n_demo:,} synthetic PaySim-style rows (not real data)")
        df = clean_dataset(generate_demo_transactions(n=n_demo, seed=seed))
        mode = "demo-synthetic"
    else:
        if not data_path or not Path(data_path).exists():
            raise FileNotFoundError("CSV not found. Download PaySim from Kaggle into data/ "
                                    "or run with --demo.")
        df = load_dataset(data_path)
        mode = "paysim"

    train_df, val_df, test_df = time_split(df)
    print(f"[split] train={len(train_df):,} val={len(val_df):,} test={len(test_df):,}")

    # Training-only resampling for very large data: keep ALL fraud, sample the rest.
    if len(train_df) > max_train_rows:
        fraud_part = train_df[train_df.isFraud == 1]
        keep = max(max_train_rows - len(fraud_part), 1)
        train_df = pd.concat([fraud_part, train_df[train_df.isFraud == 0].sample(keep, random_state=seed)])
        print(f"[train] subsampled majority class for training only -> {len(train_df):,} rows")

    X_tr, y_tr = train_df[RAW_FEATURES], train_df["isFraud"].values
    X_va, y_va = val_df[RAW_FEATURES], val_df["isFraud"].values
    X_te, y_te = test_df[RAW_FEATURES], test_df["isFraud"].values

    # ---- fit every candidate on TRAIN only
    fitted, val_scores = {}, {}
    for name, clf in candidate_models(seed).items():
        pipe = Pipeline([("prep", build_preprocessor()), ("clf", clf)])
        pipe.fit(X_tr, y_tr)
        proba = pipe.predict_proba(X_va)[:, 1]
        fitted[name] = pipe
        val_scores[name] = evaluate(y_va, proba, 0.5)
        print(f"[val] {name:20s} PR-AUC={val_scores[name]['pr_auc']}  ROC-AUC={val_scores[name]['roc_auc']}")

    # ---- select by validation PR-AUC (the right metric for rare positives)
    best_name = max(val_scores, key=lambda n: val_scores[n]["pr_auc"])
    best = fitted[best_name]
    threshold = best_f1_threshold(y_va, best.predict_proba(X_va)[:, 1])
    print(f"[select] best model: {best_name}; validation F1-optimal threshold = {threshold:.3f}")

    test_metrics = {n: evaluate(y_te, p.predict_proba(X_te)[:, 1], threshold if n == best_name else 0.5)
                    for n, p in fitted.items()}

    # ---- Isolation Forest: fitted on TRAIN rows only, labels NOT used
    iso_prep = build_preprocessor()
    iso_train = X_tr.sample(min(len(X_tr), 200_000), random_state=seed)
    iso = IsolationForest(n_estimators=150, contamination=0.02, random_state=seed, n_jobs=-1)
    iso_pipe = Pipeline([("prep", iso_prep), ("iso", iso)]).fit(iso_train)
    raw = -iso_pipe.decision_function(iso_train)
    lo, hi = float(np.percentile(raw, 50)), float(np.percentile(raw, 99.9))
    iso_test = -iso_pipe.decision_function(X_te)
    anomaly_summary = {
        "flag_rate_test": round(float((iso_pipe.predict(X_te) == -1).mean()), 4),
        "roc_auc_vs_label_test": round(float(roc_auc_score(y_te, iso_test)), 4),
        "note": "Anomaly != fraud. Shown only to describe how well 'unusual' overlaps with labelled fraud.",
    }

    rf_like = best.named_steps["clf"]
    importances = {}
    if hasattr(rf_like, "feature_importances_"):
        names = best.named_steps["prep"].named_steps["encode"].get_feature_names_out()
        top = sorted(zip(names, rf_like.feature_importances_), key=lambda x: -x[1])[:10]
        importances = {n.split("__")[-1]: round(float(v), 4) for n, v in top}

    # ---- save
    joblib.dump(best, out_dir / ModelService.CLASSIFIER_FILE)
    joblib.dump({"pipeline": iso_pipe, "lo": lo, "hi": hi}, out_dir / ModelService.ANOMALY_FILE)
    meta = {
        "mode": mode,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "best_model": best_name,
        "selection_metric": "validation PR-AUC",
        "threshold": threshold,
        "sklearn_version": sklearn.__version__,
        "features": RAW_FEATURES,
        "rows": {"total": int(len(df)), "train": int(len(train_df)), "validation": int(len(val_df)),
                 "test": int(len(test_df)), "fraud_rate": round(float(df.isFraud.mean()), 5)},
        "validation_metrics": val_scores,
        "test_metrics": test_metrics,
        "anomaly_detector": anomaly_summary,
        "top_feature_importances": importances,
        "warning": ("Trained on SYNTHETIC demo data - metrics say nothing about real-world performance."
                    if mode.startswith("demo") else
                    "PaySim is synthetic; do not extrapolate these metrics to real banking data."),
    }

    # Risk-level report on the validation split, to help tune SCORING thresholds.
    (out_dir / ModelService.META_FILE).write_text(json.dumps(meta, indent=2))
    svc = ModelService()
    svc.load(out_dir)
    meta["risk_level_report_validation"] = risk_level_report(svc, val_df)
    (out_dir / ModelService.META_FILE).write_text(json.dumps(meta, indent=2))
    print(f"[save] models written to {out_dir}")
    return meta


def risk_level_report(svc, df, max_rows=20000):
    """How many transactions land in each risk level, and what share of them are labelled fraud?"""
    if len(df) > max_rows:
        fr = df[df.isFraud == 1]
        df = pd.concat([fr.head(max_rows // 4), df[df.isFraud == 0].head(max_rows - min(len(fr), max_rows // 4))])
    records = [{k: (r[k] if k == "type" else float(r[k])) for k in RAW_FEATURES}
               for _, r in df.iterrows()]
    results = analyze_records(records, svc, lambda rec: 0, RULES, SCORING)
    out = {}
    levels = np.array([r["risk_level"] for r in results])
    labels = df["isFraud"].values
    for lvl in ("Low", "Medium", "High"):
        mask = levels == lvl
        out[lvl] = {"transactions": int(mask.sum()),
                    "labelled_fraud": int(labels[mask].sum()),
                    "fraud_share": round(float(labels[mask].mean()), 4) if mask.any() else None}
    out["note"] = "Sample enriched with fraud rows; shares are not real-world rates."
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", help="Path to PaySim CSV")
    ap.add_argument("--demo", action="store_true", help="Use synthetic demo data")
    ap.add_argument("--out", help="Output directory (default: models/)")
    ap.add_argument("--demo-rows", type=int, default=60000)
    ap.add_argument("--max-train-rows", type=int, default=400_000)
    args = ap.parse_args()
    if not args.demo and not args.data:
        default = next(iter(sorted((ROOT / "data").glob("*.csv"))), None)
        if default is None:
            sys.exit("No CSV in data/. Download PaySim (see README) or run with --demo.")
        args.data = str(default)
    meta = train(args.data, args.demo, args.out, args.demo_rows, args.max_train_rows)
    print(json.dumps({k: meta[k] for k in ("mode", "best_model", "threshold")}, indent=2))
    print("Test metrics (best model):", json.dumps(meta["test_metrics"][meta["best_model"]], indent=2))


if __name__ == "__main__":
    main()
