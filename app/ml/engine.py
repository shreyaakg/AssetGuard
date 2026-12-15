"""
ML engine — trains an IsolationForest anomaly detector and a RandomForest
RUL (Remaining Useful Life) regressor on sensor readings, then exposes
predict() for inference.
"""
import os
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest, RandomForestRegressor
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline

_FEATURES = ["temperature", "vibration", "pressure", "current"]
_MODEL_DIR = os.environ.get("MODEL_DIR", "app/ml/models")

os.makedirs(_MODEL_DIR, exist_ok=True)

_ANOMALY_PATH = os.path.join(_MODEL_DIR, "anomaly.joblib")
_RUL_PATH     = os.path.join(_MODEL_DIR, "rul.joblib")


def _build_anomaly_pipeline() -> Pipeline:
    return Pipeline([
        ("scaler", StandardScaler()),
        ("iso",    IsolationForest(contamination=0.05, random_state=42)),
    ])


def _build_rul_pipeline() -> Pipeline:
    return Pipeline([
        ("scaler", StandardScaler()),
        ("rf",     RandomForestRegressor(n_estimators=100, random_state=42)),
    ])


def train(readings_df: pd.DataFrame) -> dict:
    """
    Train both models from a DataFrame with columns:
    temperature, vibration, pressure, current, rul_days (optional for RUL).
    Returns a dict with training summary.
    """
    df = readings_df.dropna(subset=_FEATURES)
    X = df[_FEATURES].values

    # Anomaly model
    anomaly_pipe = _build_anomaly_pipeline()
    anomaly_pipe.fit(X)
    joblib.dump(anomaly_pipe, _ANOMALY_PATH)

    result = {"anomaly_samples": len(X)}

    # RUL model — only if rul_days column present
    if "rul_days" in df.columns:
        rul_df = df.dropna(subset=["rul_days"])
        if len(rul_df) >= 10:
            rul_pipe = _build_rul_pipeline()
            rul_pipe.fit(rul_df[_FEATURES].values, rul_df["rul_days"].values)
            joblib.dump(rul_pipe, _RUL_PATH)
            result["rul_samples"] = len(rul_df)

    return result


def predict(features: dict) -> dict:
    """
    Run inference on a single reading dict with keys:
    temperature, vibration, pressure, current.
    Returns prediction_type, predicted_value, confidence_score.
    """
    row = np.array([[features.get(f) or 0.0 for f in _FEATURES]])

    # Prefer RUL if model exists
    if os.path.exists(_RUL_PATH):
        pipe = joblib.load(_RUL_PATH)
        rul = float(pipe.predict(row)[0])
        # Confidence: inverse of tree std
        trees = pipe.named_steps["rf"].estimators_
        preds = np.array([t.predict(pipe.named_steps["scaler"].transform(row))[0] for t in trees])
        std = float(np.std(preds))
        confidence = max(0.0, min(1.0, 1.0 - std / (abs(rul) + 1e-6)))
        return {"prediction_type": "rul", "predicted_value": round(rul, 2),
                "confidence_score": round(confidence, 3)}

    if os.path.exists(_ANOMALY_PATH):
        pipe = joblib.load(_ANOMALY_PATH)
        score = pipe.decision_function(row)[0]          # higher = more normal
        label = pipe.predict(row)[0]                    # -1 anomaly, 1 normal
        # Map to failure probability 0–1
        prob = float(np.clip(0.5 - score * 0.5, 0.0, 1.0))
        confidence = abs(score) / (abs(score) + 1.0)
        return {"prediction_type": "failure_probability", "predicted_value": round(prob, 3),
                "confidence_score": round(confidence, 3)}

    # No model trained yet — return a simple heuristic
    temp = features.get("temperature") or 0.0
    vib  = features.get("vibration")   or 0.0
    prob = min(1.0, (max(0, temp - 70) / 30 + max(0, vib - 5) / 5) / 2)
    return {"prediction_type": "failure_probability", "predicted_value": round(prob, 3),
            "confidence_score": 0.5}


def models_trained() -> bool:
    return os.path.exists(_ANOMALY_PATH) or os.path.exists(_RUL_PATH)
