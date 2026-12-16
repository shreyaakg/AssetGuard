import csv
import io
from datetime import datetime, timedelta, timezone

import pytest

from app import db
from app.ml import engine
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.asset import Asset, AssetStatus
from app.models.prediction import Prediction
from app.models.sensor import SensorReading
from app.models.work_order import WorkOrder, WorkOrderPriority, WorkOrderStatus


@pytest.fixture
def prediction_stub(monkeypatch):
    def predict(features):
        temperature = features.get("temperature") or 0
        vibration = features.get("vibration") or 0
        pressure = features.get("pressure") or 0
        current = features.get("current") or 0
        if temperature > 100 or vibration > 4 or pressure > 800 or current > 200:
            probability = 0.9
        elif temperature > 70 or vibration > 2 or pressure > 600 or current > 100:
            probability = 0.55
        else:
            probability = 0.1
        return {
            "prediction_type": "failure_probability",
            "predicted_value": probability,
            "failure_probability": probability,
            "health_score": round((1 - probability) * 100),
            "confidence_score": max(probability, 1 - probability),
            "explanation": "Test classifier result.",
            "test_accuracy": 0.9,
            "training_data_source": "test fixture",
            "model_version": "test-model",
        }

    monkeypatch.setattr(engine, "models_trained", lambda: True)
    monkeypatch.setattr(engine, "predict", predict)


def _asset_id(app):
    with app.app_context():
        return Asset.query.filter_by(asset_code="CH-001").one().id


def _sensor_values(temperature=110):
    return {
        "temperature": str(temperature),
        "vibration": "5" if temperature > 100 else "0.5",
        "pressure": "850" if temperature > 100 else "400",
        "current": "220" if temperature > 100 else "30",
        "power_consumption": "250" if temperature > 100 else "20",
        "operating_hours": "1200",
    }


def _upload_csv(client, asset_id, values):
    output = io.StringIO()
    fields = [
        "asset_id", "timestamp", "temperature", "vibration", "pressure",
        "current", "power_consumption", "operating_hours",
    ]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    writer.writerow({"asset_id": asset_id, **values})
    return client.post(
        "/sensors/upload",
        data={"csv_file": (io.BytesIO(output.getvalue().encode()), "readings.csv")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )


@pytest.mark.parametrize("source", ["manual", "csv", "api", "simulator"])
def test_sensor_ingestion_sources_create_predictions_alerts_and_work_orders(
    source, admin_client, app, prediction_stub
):
    asset_id = _asset_id(app)
    values = _sensor_values()
    if source == "manual":
        response = admin_client.post(
            "/sensors/new",
            data={"asset_id": asset_id, **values},
            follow_redirects=True,
        )
    elif source == "csv":
        response = _upload_csv(admin_client, asset_id, values)
    elif source == "api":
        response = admin_client.post(
            "/sensors/api/ingest",
            json={"asset_id": asset_id, **{key: float(value) for key, value in values.items()}},
        )
        assert response.get_json()["predictions_created"] == 1
    else:
        response = admin_client.post(
            "/sensors/simulate",
            data={"asset_id": asset_id, "mode": "critical", "count": "1"},
            follow_redirects=True,
        )

    expected_status = 201 if source == "api" else 200
    assert response.status_code == expected_status
    with app.app_context():
        assert Prediction.query.filter_by(asset_id=asset_id).count() == 1
        asset = db.session.get(Asset, asset_id)
        assert asset.operating_status == AssetStatus.CRITICAL
        alert = Alert.query.filter_by(asset_id=asset_id).one()
        assert alert.severity == AlertSeverity.CRITICAL
        assert alert.status == AlertStatus.OPEN
        work_order = WorkOrder.query.filter_by(asset_id=asset_id).one()
        assert work_order.priority == WorkOrderPriority.URGENT
        assert work_order.status == WorkOrderStatus.OPEN


def test_warning_creates_one_early_warning_alert_without_work_order(
    admin_client, app, prediction_stub
):
    asset_id = _asset_id(app)
    values = _sensor_values(temperature=75)
    for _ in range(2):
        admin_client.post(
            "/sensors/new",
            data={"asset_id": asset_id, **values},
            follow_redirects=True,
        )

    with app.app_context():
        asset = db.session.get(Asset, asset_id)
        assert asset.operating_status == AssetStatus.WARNING
        alerts = Alert.query.filter_by(asset_id=asset_id).all()
        assert len(alerts) == 1
        assert alerts[0].severity == AlertSeverity.HIGH
        assert alerts[0].status == AlertStatus.OPEN
        assert WorkOrder.query.filter_by(asset_id=asset_id).count() == 0


def test_model_risk_updates_status_even_when_reading_condition_is_normal(
    admin_client, app, monkeypatch
):
    def high_risk_prediction(features):
        return {
            "prediction_type": "failure_probability",
            "predicted_value": 0.9,
            "failure_probability": 0.9,
            "health_score": 10,
            "confidence_score": 0.9,
            "explanation": "High model risk.",
            "test_accuracy": 0.9,
            "training_data_source": "test fixture",
            "model_version": "test-model",
        }

    monkeypatch.setattr(engine, "models_trained", lambda: True)
    monkeypatch.setattr(engine, "predict", high_risk_prediction)
    asset_id = _asset_id(app)
    admin_client.post(
        "/sensors/new",
        data={"asset_id": asset_id, **_sensor_values(temperature=25)},
    )

    with app.app_context():
        reading = SensorReading.query.filter_by(asset_id=asset_id).one()
        assert reading.condition == "normal"
        assert db.session.get(Asset, asset_id).operating_status == AssetStatus.CRITICAL
        assert Alert.query.filter_by(asset_id=asset_id).one().severity == AlertSeverity.CRITICAL
        assert WorkOrder.query.filter_by(asset_id=asset_id).count() == 1


def test_active_critical_alert_and_work_order_are_not_duplicated(
    admin_client, app, prediction_stub
):
    asset_id = _asset_id(app)
    values = _sensor_values()
    admin_client.post("/sensors/new", data={"asset_id": asset_id, **values})
    with app.app_context():
        alert = Alert.query.filter_by(asset_id=asset_id).one()
        work_order = WorkOrder.query.filter_by(asset_id=asset_id).one()
        alert.status = AlertStatus.ACKNOWLEDGED
        work_order.status = WorkOrderStatus.IN_PROGRESS
        db.session.commit()

    admin_client.post("/sensors/new", data={"asset_id": asset_id, **values})

    with app.app_context():
        assert Alert.query.filter_by(asset_id=asset_id).count() == 1
        assert WorkOrder.query.filter_by(asset_id=asset_id).count() == 1


def test_older_reading_does_not_overwrite_newer_asset_status(
    admin_client, app, prediction_stub
):
    asset_id = _asset_id(app)
    newer = datetime.now(timezone.utc)
    admin_client.post(
        "/sensors/new",
        data={
            "asset_id": asset_id,
            "timestamp": newer.isoformat(),
            **_sensor_values(),
        },
    )
    older = newer - timedelta(hours=1)
    admin_client.post(
        "/sensors/new",
        data={
            "asset_id": asset_id,
            "timestamp": older.isoformat(),
            **_sensor_values(temperature=25),
        },
    )

    with app.app_context():
        asset = db.session.get(Asset, asset_id)
        assert asset.operating_status == AssetStatus.CRITICAL
        assert Prediction.query.filter_by(asset_id=asset_id).count() == 2
        assert Alert.query.filter_by(asset_id=asset_id).count() == 1
        assert WorkOrder.query.filter_by(asset_id=asset_id).count() == 1


def test_insufficient_sensor_data_is_saved_without_prediction_or_status_change(
    admin_client, app, prediction_stub
):
    asset_id = _asset_id(app)
    response = admin_client.post(
        "/sensors/api/ingest",
        json={"asset_id": asset_id, "temperature": 22.0},
    )

    assert response.status_code == 201
    assert response.get_json()["created"] == 1
    assert response.get_json()["predictions_created"] == 0
    assert response.get_json()["automation_warnings"]
    with app.app_context():
        assert SensorReading.query.filter_by(asset_id=asset_id).count() == 1
        assert Prediction.query.filter_by(asset_id=asset_id).count() == 0
        assert Alert.query.filter_by(asset_id=asset_id).count() == 0
        assert WorkOrder.query.filter_by(asset_id=asset_id).count() == 0
        assert db.session.get(Asset, asset_id).operating_status == AssetStatus.HEALTHY


def test_critical_condition_still_alerts_when_ml_data_is_insufficient(
    admin_client, app, prediction_stub
):
    asset_id = _asset_id(app)
    response = admin_client.post(
        "/sensors/api/ingest",
        json={"asset_id": asset_id, "temperature": 110},
    )

    assert response.status_code == 201
    assert response.get_json()["predictions_created"] == 0
    with app.app_context():
        assert Prediction.query.filter_by(asset_id=asset_id).count() == 0
        assert Alert.query.filter_by(
            asset_id=asset_id, severity=AlertSeverity.CRITICAL
        ).count() == 1
        assert WorkOrder.query.filter_by(
            asset_id=asset_id, priority=WorkOrderPriority.URGENT
        ).count() == 1
        assert db.session.get(Asset, asset_id).operating_status == AssetStatus.HEALTHY


def test_missing_saved_model_does_not_trigger_retraining(
    admin_client, app, monkeypatch
):
    asset_id = _asset_id(app)
    monkeypatch.setattr(engine, "models_trained", lambda: False)
    monkeypatch.setattr(
        engine,
        "train",
        lambda readings=None: pytest.fail("Sensor ingestion must not retrain the model."),
    )

    response = admin_client.post(
        "/sensors/new",
        data={"asset_id": asset_id, **_sensor_values()},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"saved ML model is unavailable" in response.data
    with app.app_context():
        assert SensorReading.query.filter_by(asset_id=asset_id).count() == 1
        assert Prediction.query.filter_by(asset_id=asset_id).count() == 0
