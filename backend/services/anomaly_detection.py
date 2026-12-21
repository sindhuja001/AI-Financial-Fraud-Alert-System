"""Isolation Forest anomaly detector.

An anomaly means "unusual compared with the training data" - NOT "fraud".
The model is fitted only on training rows (no labels used) by scripts/train_model.py.
"""
import joblib
import numpy as np

from backend.services.features import records_to_frame


class AnomalyDetector:
    def __init__(self):
        self.pipeline = None   # Pipeline(preprocessor, IsolationForest)
        self.lo = 0.0          # raw score at the training median  -> normalised 0
        self.hi = 1.0          # raw score at training 99.9th pct   -> normalised 1

    @property
    def ready(self):
        return self.pipeline is not None

    def load(self, path):
        bundle = joblib.load(path)
        self.pipeline, self.lo, self.hi = bundle["pipeline"], bundle["lo"], bundle["hi"]

    @staticmethod
    def raw_scores(pipeline, frame):
        # decision_function: lower = more abnormal. Flip so higher = more anomalous.
        return -pipeline.decision_function(frame)

    def score(self, records):
        """Return (flags, scores) lists. score is normalised to 0..1."""
        frame = records_to_frame(records)
        raw = self.raw_scores(self.pipeline, frame)
        flags = (self.pipeline.predict(frame) == -1)
        norm = np.clip((raw - self.lo) / max(self.hi - self.lo, 1e-9), 0, 1)
        return flags.tolist(), norm.tolist()
