import pandas as pd
import pytest

from app import db
from app.ml import engine
from app.models.asset import Asset
from app.models.prediction import Prediction
from app.models.sensor import SensorReading


@pytest.fixture
def model_artifact(tmp_path, monkeypatch):
    path = tmp_path / "failure_classifier.joblib"
    monkeypatch.setattr(engine, "_MODEL_PATH", str(path))
    return path


def _labeled_sensor_rows():
    rows = []
    for index in range(24):
        rows.append({
            "temperature": 25 + index * 0.1,
            "vibration": 0.5 + index * 0.01,
            "pressure": 400 + index,
            "current": 30 + index,
            "power_consumption": 20 + index,
            "operating_hours": 1000 + index * 10,
            "condition": "normal",
        })
        rows.append({
            "temperature": 105 + index * 0.1,
            "vibration": 5 + index * 0.01,
            "pressure": 850 + index,
            "current": 210 + index,
            "power_consumption": 250 + index,
            "operating_hours": 5000 + index * 10,
            "condition": "critical",
        })
    return pd.DataFrame(rows)


def _asset_id(app):
    with app.app_context():
        return Asset.query.filter_by(asset_code="CH-001").one().id


def test_training_uses_sufficient_labeled_sensor_rows(model_artifact):
    summary = engine.train(_labeled_sensor_rows())

    assert summary["training_data_source"] == "sensor_readings"
    assert summary["training_samples"] > 0
    assert summary["test_samples"] > 0
    assert 0.0 <= summary["test_accuracy"] <= 1.0
    assert model_artifact.exists()


def test_synthetic_training_is_reproducible_and_labeled(model_artifact):
    first = engine.train(pd.DataFrame())
    second = engine.train(pd.DataFrame())

    assert first["training_data_source"] == "synthetic"
    assert "Synthetic" in first["source_description"]
    assert first["test_accuracy"] == second["test_accuracy"]
    assert model_artifact.exists()


def test_prediction_returns_probability_health_and_explanation(model_artifact):
    engine.train()
    result = engine.predict({
        "temperature": 100,
        "vibration": 5,
        "pressure": 800,
        "current": 200,
        "power_consumption": 220,
        "operating_hours": 6000,
    })

    assert 0.0 <= result["failure_probability"] <= 1.0
    assert result["health_score"] == round((1 - result["failure_probability"]) * 100)
    assert 0.0 <= result["test_accuracy"] <= 1.0
    assert result["training_data_source"] == "synthetic"
    assert "model inputs" in result["explanation"]


def test_prediction_requires_two_finite_sensor_values(model_artifact):
    with pytest.raises(ValueError, match="At least 2 sensor measurements"):
        engine.predict({"temperature": 25})
    with pytest.raises(ValueError, match="finite number"):
        engine.predict({"temperature": float("inf"), "vibration": 1})


def test_rul_heuristic_and_maintenance_thresholds():
    features = {
        "temperature": 25,
        "vibration": 0.5,
        "pressure": 400,
        "current": 30,
        "power_consumption": 20,
        "operating_hours": 1000,
    }

    routine = engine.estimate_rul(0.2, features)
    planned = engine.estimate_rul(0.8, features)
    urgent = engine.estimate_rul(0.98, features)

    assert routine["estimated_rul_days"] == 292.0
    assert "routine monitoring" in routine["maintenance_recommendation"]
    assert planned["estimated_rul_days"] == 73.0
    assert "within 30 days" in planned["maintenance_recommendation"]
    assert urgent["estimated_rul_days"] == 7.3
    assert "Urgent" in urgent["maintenance_recommendation"]
    assert routine["rul_method"] == "risk-based heuristic"


def test_rul_heuristic_handles_insufficient_or_invalid_data():
    insufficient = engine.estimate_rul(
        0.5, {"temperature": 25, "vibration": 1}
    )
    invalid = engine.estimate_rul(
        float("nan"),
        {"temperature": 25, "vibration": 1, "pressure": 400},
    )

    assert insufficient["estimated_rul_days"] is None
    assert "at least 3" in insufficient["maintenance_recommendation"]
    assert invalid["estimated_rul_days"] is None


def _stub_prediction(monkeypatch, failure_probability=0.2):
    result = {
        "prediction_type": "failure_probability",
        "predicted_value": failure_probability,
        "failure_probability": failure_probability,
        "health_score": round((1 - failure_probability) * 100),
        "confidence_score": max(failure_probability, 1 - failure_probability),
        "explanation": "Stub prediction for the RUL route test.",
        "test_accuracy": 0.9,
        "training_data_source": "synthetic",
        "model_version": "rf-classifier-1.0",
    }
    monkeypatch.setattr(engine, "models_trained", lambda: True)
    monkeypatch.setattr(engine, "predict", lambda features, readings=None: result)


def test_prediction_route_saves_and_displays_rul(admin_client, app, monkeypatch):
    _stub_prediction(monkeypatch)
    asset_id = _asset_id(app)
    features = {
        "temperature": 25,
        "vibration": 0.5,
        "pressure": 400,
        "current": 30,
        "power_consumption": 20,
        "operating_hours": 1000,
    }
    with app.app_context():
        db.session.add(SensorReading(asset_id=asset_id, **features))
        db.session.commit()

    response = admin_client.post(
        f"/predictions/run/{asset_id}",
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"estimated RUL 292.0 days" in response.data
    with app.app_context():
        prediction = Prediction.query.filter_by(asset_id=asset_id).one()
        details = prediction.input_features["prediction"]
        assert details["estimated_rul_days"] == 292.0
        assert details["rul_method"] == "risk-based heuristic"
        assert details["maintenance_recommendation"]

    page = admin_client.get("/predictions/")
    assert b"Estimated RUL" in page.data
    assert b"~292.0 days (estimate)" in page.data
    assert b"Continue routine monitoring" in page.data


def test_prediction_saves_recommendation_but_no_rul_with_sparse_data(
    admin_client, app, monkeypatch
):
    _stub_prediction(monkeypatch)
    asset_id = _asset_id(app)
    with app.app_context():
        db.session.add(SensorReading(
            asset_id=asset_id,
            temperature=25,
            vibration=0.5,
        ))
        db.session.commit()

    admin_client.post(f"/predictions/run/{asset_id}")

    with app.app_context():
        prediction = Prediction.query.filter_by(asset_id=asset_id).one()
        details = prediction.input_features["prediction"]
        assert details["estimated_rul_days"] is None
        assert "at least 3" in details["maintenance_recommendation"]

    page = admin_client.get("/predictions/")
    assert b"Not estimated" in page.data
    assert b"Insufficient sensor data for an RUL estimate" in page.data


def test_existing_prediction_rows_are_not_modified(admin_client, app, model_artifact):
    asset_id = _asset_id(app)
    original_features = {
        "temperature": 25,
        "vibration": 0.5,
        "pressure": 400,
        "current": 30,
        "power_consumption": 20,
        "operating_hours": 1000,
    }
    with app.app_context():
        prediction = Prediction(
            asset_id=asset_id,
            prediction_type="failure_probability",
            predicted_value=0.2,
            confidence_score=0.8,
            model_version="existing",
            input_features=original_features,
        )
        db.session.add(prediction)
        db.session.commit()
        prediction_id = prediction.id

    page = admin_client.get("/predictions/")
    assert b"~292.0 days (estimate)" in page.data

    with app.app_context():
        prediction = db.session.get(Prediction, prediction_id)
        assert prediction.input_features == original_features
        assert Prediction.query.count() == 1
    assert not model_artifact.exists()


def test_asset_prediction_is_saved_with_explanation(admin_client, app, monkeypatch):
    _stub_prediction(monkeypatch)
    asset_id = _asset_id(app)
    with app.app_context():
        db.session.add(SensorReading(
            asset_id=asset_id,
            temperature=25,
            vibration=0.5,
            pressure=400,
            current=30,
            power_consumption=20,
            operating_hours=1000,
        ))
        db.session.commit()

    response = admin_client.post(
        f"/predictions/run/{asset_id}",
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"health score" in response.data.lower()
    assert b"test accuracy" in response.data.lower()

    with app.app_context():
        prediction = Prediction.query.filter_by(asset_id=asset_id).one()
        details = prediction.input_features["prediction"]
        assert 0 <= details["health_score"] <= 100
        assert 0 <= prediction.predicted_value <= 1
        assert details["explanation"]
        assert details["test_accuracy"] == 0.9
        assert prediction.input_features["power_consumption"] == 20
        assert prediction.input_features["operating_hours"] == 1000

    index = admin_client.get("/predictions/")
    assert b"Random Forest holdout test accuracy" in index.data
    assert b"Estimated Failure Probability" in index.data


def test_prediction_does_not_train_when_saved_model_is_unavailable(
    admin_client, app, monkeypatch, model_artifact
):
    monkeypatch.setattr(engine, "models_trained", lambda: False)
    monkeypatch.setattr(
        engine,
        "train",
        lambda readings=None: pytest.fail("Automated prediction must not retrain the model."),
    )
    asset_id = _asset_id(app)
    with app.app_context():
        rows = _labeled_sensor_rows().iloc[:20]
        db.session.add_all([
            SensorReading(
                asset_id=asset_id,
                temperature=float(row.temperature),
                vibration=float(row.vibration),
                pressure=float(row.pressure),
                current=float(row.current),
                power_consumption=float(row.power_consumption),
                operating_hours=float(row.operating_hours),
                condition=row.condition,
            )
            for row in rows.itertuples(index=False)
        ])
        db.session.commit()

    response = admin_client.post(
        f"/predictions/run/{asset_id}",
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"saved ML model is unavailable" in response.data
    with app.app_context():
        assert Prediction.query.filter_by(asset_id=asset_id).count() == 0
        assert SensorReading.query.filter_by(asset_id=asset_id).count() == 20
    assert not model_artifact.exists()


def test_asset_without_sensor_readings_is_handled(admin_client, app, model_artifact):
    asset_id = _asset_id(app)

    response = admin_client.post(
        f"/predictions/run/{asset_id}",
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"No sensor readings found" in response.data
    with app.app_context():
        assert Prediction.query.filter_by(asset_id=asset_id).count() == 0
    assert not model_artifact.exists()


def test_asset_with_insufficient_sensor_values_is_handled(admin_client, app, model_artifact):
    asset_id = _asset_id(app)
    with app.app_context():
        db.session.add(SensorReading(asset_id=asset_id, temperature=25))
        db.session.commit()

    response = admin_client.post(
        f"/predictions/run/{asset_id}",
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"At least 2 sensor measurements" in response.data
    with app.app_context():
        assert Prediction.query.filter_by(asset_id=asset_id).count() == 0
    assert not model_artifact.exists()


def test_training_page_uses_synthetic_fallback_and_shows_accuracy(
    admin_client, model_artifact
):
    response = admin_client.post("/predictions/train", follow_redirects=True)

    assert response.status_code == 200
    assert b"holdout test accuracy" in response.data.lower()
    assert b"Synthetic labeled sensor data" in response.data
    assert b"Random Forest holdout test accuracy" in response.data
    assert model_artifact.exists()
