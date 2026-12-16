"""Reproducible Random Forest model for sensor-based asset failure risk."""
import os

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import accuracy_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

FEATURES = [
    "temperature",
    "vibration",
    "pressure",
    "current",
    "power_consumption",
    "operating_hours",
]
MIN_PREDICTION_FEATURES = 2
MODEL_VERSION = "rf-classifier-1.0"
RANDOM_STATE = 42
_MIN_REAL_SAMPLES = 20
_MIN_REAL_SAMPLES_PER_CLASS = 4
_MODEL_DIR = os.environ.get("MODEL_DIR", "app/ml/models")
_MODEL_PATH = os.path.join(_MODEL_DIR, "failure_classifier.joblib")


def _synthetic_training_data(sample_count: int = 600) -> tuple[pd.DataFrame, np.ndarray]:
    """Create deterministic, labeled normal/critical sensor examples."""
    rng = np.random.default_rng(RANDOM_STATE)
    labels = np.tile([0, 1], sample_count // 2)
    if sample_count % 2:
        labels = np.append(labels, 0)
    rng.shuffle(labels)

    healthy_means = np.array([40.0, 1.0, 450.0, 45.0, 50.0, 2500.0])
    failure_means = np.array([95.0, 5.0, 800.0, 180.0, 220.0, 6000.0])
    standard_deviations = np.array([18.0, 1.5, 200.0, 55.0, 75.0, 2200.0])
    means = np.where(labels[:, None] == 1, failure_means, healthy_means)
    values = rng.normal(means, standard_deviations)
    values[:, 0] = np.clip(values[:, 0], -20.0, 160.0)
    values[:, 1:] = np.maximum(values[:, 1:], 0.0)
    return pd.DataFrame(values, columns=FEATURES), labels.astype(int)


def _labeled_sensor_data(readings: pd.DataFrame | None):
    """Return usable real labeled rows, or None when labels are insufficient."""
    if readings is None or readings.empty or "condition" not in readings.columns:
        return None

    labels = readings["condition"].astype("string").str.lower().map({
        "normal": 0,
        "warning": 0,
        "critical": 1,
    })
    features = pd.DataFrame(index=readings.index)
    for name in FEATURES:
        if name in readings.columns:
            values = pd.to_numeric(readings[name], errors="coerce")
            features[name] = values.where(np.isfinite(values), np.nan)
        else:
            features[name] = np.nan

    usable = labels.notna() & (features.notna().sum(axis=1) >= MIN_PREDICTION_FEATURES)
    features = features.loc[usable]
    labels = labels.loc[usable].astype(int)
    counts = labels.value_counts()
    if len(labels) < _MIN_REAL_SAMPLES or any(
        counts.get(label, 0) < _MIN_REAL_SAMPLES_PER_CLASS for label in (0, 1)
    ):
        return None
    return features, labels


def _build_pipeline() -> Pipeline:
    return Pipeline([
        ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
        ("classifier", RandomForestClassifier(
            n_estimators=200,
            max_depth=8,
            min_samples_leaf=2,
            class_weight="balanced",
            random_state=RANDOM_STATE,
        )),
    ])


def train(readings: pd.DataFrame | None = None) -> dict:
    """Train and save a classifier; use synthetic labels if real labels are scarce."""
    real_data = _labeled_sensor_data(readings)
    if real_data is None:
        features, labels = _synthetic_training_data()
        data_source = "synthetic"
        source_description = (
            "Synthetic labeled sensor data (used because real labeled readings "
            "were unavailable or insufficient)."
        )
    else:
        features, labels = real_data
        data_source = "sensor_readings"
        source_description = "Labeled sensor readings from the AssetGuard database."

    x_train, x_test, y_train, y_test = train_test_split(
        features,
        labels,
        test_size=0.25,
        random_state=RANDOM_STATE,
        stratify=labels,
    )
    pipeline = _build_pipeline()
    pipeline.fit(x_train, y_train)
    accuracy = float(accuracy_score(y_test, pipeline.predict(x_test)))
    importances = pipeline.named_steps["classifier"].feature_importances_
    metadata = {
        "model_version": MODEL_VERSION,
        "training_data_source": data_source,
        "source_description": source_description,
        "test_accuracy": accuracy,
        "training_samples": int(len(x_train)),
        "test_samples": int(len(x_test)),
        "feature_importances": {
            name: float(value) for name, value in zip(FEATURES, importances)
        },
    }

    model_dir = os.path.dirname(_MODEL_PATH)
    if model_dir:
        os.makedirs(model_dir, exist_ok=True)
    joblib.dump({"model": pipeline, "metadata": metadata}, _MODEL_PATH)
    return metadata


def _load_model(readings: pd.DataFrame | None = None) -> dict:
    if not os.path.exists(_MODEL_PATH):
        train(readings)
    return joblib.load(_MODEL_PATH)


def get_model_info() -> dict | None:
    """Return saved training metrics without triggering training."""
    if not os.path.exists(_MODEL_PATH):
        return None
    return _load_model()["metadata"]


def estimate_rul(failure_probability: float, features: dict) -> dict:
    """Estimate RUL heuristically; this is not a learned lifetime prediction.

    With no equipment lifetime labels, estimated days are
    ``365 * (1 - failure_probability)``. Estimates require at least three
    finite sensor measurements. Recommend urgent maintenance at 30 days or
    less, planned maintenance at 90 days or less, and routine monitoring
    otherwise.
    """
    insufficient = {
        "estimated_rul_days": None,
        "maintenance_recommendation": (
            "Insufficient sensor data for an RUL estimate; record at least "
            "3 valid sensor measurements."
        ),
        "rul_method": "risk-based heuristic",
    }
    if not isinstance(features, dict):
        return insufficient

    try:
        probability = float(failure_probability)
    except (TypeError, ValueError, OverflowError):
        return insufficient
    if not np.isfinite(probability) or not 0.0 <= probability <= 1.0:
        return insufficient

    valid_measurements = 0
    for name in FEATURES:
        value = features.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        try:
            numeric_value = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if np.isfinite(numeric_value):
            valid_measurements += 1
    if valid_measurements < 3:
        return insufficient

    estimated_days = round(365.0 * (1.0 - probability), 1)
    if estimated_days <= 30:
        recommendation = "Urgent: arrange maintenance within 7 days."
    elif estimated_days <= 90:
        recommendation = "Schedule preventive maintenance within 30 days."
    else:
        recommendation = "Continue routine monitoring and review at planned maintenance."

    return {
        "estimated_rul_days": estimated_days,
        "maintenance_recommendation": recommendation,
        "rul_method": "risk-based heuristic",
    }


def predict(features: dict, readings: pd.DataFrame | None = None) -> dict:
    """Estimate failure probability and health from one sensor reading."""
    if not isinstance(features, dict):
        raise ValueError("Sensor features must be provided as an object.")

    parsed = {}
    for name in FEATURES:
        value = features.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            parsed[name] = np.nan
            continue
        try:
            numeric_value = float(value)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"{name} must be a finite number.") from None
        if not np.isfinite(numeric_value):
            raise ValueError(f"{name} must be a finite number.")
        parsed[name] = numeric_value

    observed_count = sum(not np.isnan(value) for value in parsed.values())
    if observed_count < MIN_PREDICTION_FEATURES:
        raise ValueError(
            f"At least {MIN_PREDICTION_FEATURES} sensor measurements are needed "
            "to run a prediction."
        )

    bundle = _load_model(readings)
    pipeline = bundle["model"]
    metadata = bundle["metadata"]
    row = pd.DataFrame([parsed], columns=FEATURES)
    probabilities = pipeline.predict_proba(row)[0]
    classes = list(pipeline.named_steps["classifier"].classes_)
    failure_probability = float(probabilities[classes.index(1)])
    health_score = int(round((1.0 - failure_probability) * 100))

    importances = metadata["feature_importances"]
    relevant = sorted(
        (name for name in FEATURES if not np.isnan(parsed[name])),
        key=lambda name: importances.get(name, 0.0),
        reverse=True,
    )[:3]
    drivers = ", ".join(f"{name}={parsed[name]:g}" for name in relevant)
    explanation = (
        f"The Random Forest estimates {failure_probability:.1%} failure probability "
        f"from this sensor pattern. The most influential available model inputs "
        f"are {drivers}. Feature importance describes the model's overall "
        "associations, not causal effects."
    )

    return {
        "prediction_type": "failure_probability",
        "predicted_value": failure_probability,
        "failure_probability": failure_probability,
        "health_score": health_score,
        "confidence_score": float(max(failure_probability, 1.0 - failure_probability)),
        "explanation": explanation,
        "test_accuracy": metadata["test_accuracy"],
        "training_data_source": metadata["training_data_source"],
        "model_version": metadata["model_version"],
    }


def models_trained() -> bool:
    return os.path.exists(_MODEL_PATH)
