"""Loads the trained classifier + anomaly detector and scores transactions."""
import json
from pathlib import Path

import joblib

from backend.services.anomaly_detection import AnomalyDetector
from backend.services.features import records_to_frame


class ModelService:
    CLASSIFIER_FILE = "fraud_pipeline.joblib"
    ANOMALY_FILE = "anomaly_model.joblib"
    META_FILE = "metadata.json"

    def __init__(self):
        self.pipeline = None
        self.anomaly = AnomalyDetector()
        self.meta = {}
        self.threshold = 0.5
        self.error = None

    @property
    def ready(self):
        return self.pipeline is not None and self.anomaly.ready

    def load(self, model_dir):
        """Load model files. Never raises: a missing model just means 'not ready'.

        SECURITY: joblib files are pickles - only load files you trained yourself.
        """
        model_dir = Path(model_dir)
        try:
            self.pipeline = joblib.load(model_dir / self.CLASSIFIER_FILE)
            self.anomaly.load(model_dir / self.ANOMALY_FILE)
            self.meta = json.loads((model_dir / self.META_FILE).read_text())
            self.threshold = float(self.meta.get("threshold", 0.5))
            self.error = None
        except FileNotFoundError:
            self.pipeline = None
            self.error = "Model files not found. Run: python scripts/train_model.py --demo"
        except Exception as exc:  # corrupt file, version mismatch, ...
            self.pipeline = None
            self.error = f"Could not load model: {type(exc).__name__}"
        return self.ready

    def score(self, records):
        """Score a list of validated transaction dicts in one vectorised call."""
        if not self.ready:
            raise RuntimeError(self.error or "Model not loaded")
        frame = records_to_frame(records)
        probs = self.pipeline.predict_proba(frame)[:, 1]
        flags, anomaly_scores = self.anomaly.score(records)
        return [
            {
                "fraud_probability": float(p),
                "predicted_fraud": bool(p >= self.threshold),
                "anomaly_flag": bool(f),
                "anomaly_score": float(a),
            }
            for p, f, a in zip(probs, flags, anomaly_scores)
        ]
