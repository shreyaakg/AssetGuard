from datetime import date, datetime, timezone

from app import db
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.asset import Asset
from app.models.maintenance import MaintenanceSchedule
from app.models.prediction import Prediction
from app.models.sensor import SensorReading
from app.models.user import User
from app.models.work_order import WorkOrder, WorkOrderPriority, WorkOrderStatus
from app.reports import routes as report_routes


def _asset_id(app):
    with app.app_context():
        return Asset.query.filter_by(asset_code="CH-001").one().id


def test_reports_page_keeps_summary_and_offers_asset_selection(admin_client, app):
    asset_id = _asset_id(app)

    response = admin_client.get("/reports/")

    assert response.status_code == 200
    assert b"Summary Report" in response.data
    assert b"Individual Asset Report" in response.data
    assert b"asset_id" in response.data
    assert str(asset_id).encode() in response.data


def test_summary_pdf_remains_available(admin_client):
    response = admin_client.get("/reports/summary/pdf")

    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.headers["Content-Disposition"].endswith(
        'filename=assetguard_summary.pdf'
    )
    assert response.data.startswith(b"%PDF")


def test_asset_pdf_handles_missing_data(admin_client, app):
    asset_id = _asset_id(app)

    response = admin_client.get(f"/reports/asset/pdf?asset_id={asset_id}")

    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.data.startswith(b"%PDF")
    assert len(response.data) > 1000


def test_asset_pdf_includes_existing_asset_and_maintenance_data(
    admin_client, app, monkeypatch
):
    captured_tables = []
    original_report_table = report_routes._report_table

    def capture_report_table(rows, *args, **kwargs):
        captured_tables.extend(rows)
        return original_report_table(rows, *args, **kwargs)

    monkeypatch.setattr(report_routes, "_report_table", capture_report_table)
    with app.app_context():
        asset = Asset.query.filter_by(asset_code="CH-001").one()
        creator = User.query.filter_by(email="admin@test.com").one()
        asset_id = asset.id
        db.session.add(SensorReading(
            asset_id=asset_id,
            temperature=25.5,
            vibration=0.8,
            pressure=450,
            current=35,
            power_consumption=18.5,
            operating_hours=1200,
            data_source="manual",
            condition="normal",
            timestamp=datetime.now(timezone.utc),
        ))
        db.session.add(Prediction(
            asset_id=asset_id,
            prediction_type="failure_probability",
            predicted_value=0.2,
            confidence_score=0.8,
            model_version="rf-classifier-1.0",
            input_features={
                "temperature": 25.5,
                "vibration": 0.8,
                "pressure": 450,
                "current": 35,
                "power_consumption": 18.5,
                "operating_hours": 1200,
                "prediction": {
                    "health_score": 80,
                    "failure_probability": 0.2,
                    "test_accuracy": 0.95,
                    "training_data_source": "synthetic",
                    "estimated_rul_days": 292,
                    "rul_method": "risk-based heuristic",
                    "explanation": "Temperature and vibration indicate normal operation.",
                    "maintenance_recommendation": "Continue routine monitoring.",
                },
            },
        ))
        db.session.add(Alert(
            asset_id=asset_id,
            title="Sensor condition warning",
            message="Elevated vibration detected.",
            severity=AlertSeverity.HIGH,
            status=AlertStatus.OPEN,
        ))
        db.session.add(WorkOrder(
            asset_id=asset_id,
            title="Inspect pump",
            description="Inspect the pump bearings.",
            priority=WorkOrderPriority.MEDIUM,
            status=WorkOrderStatus.COMPLETED,
            created_by_id=creator.id,
            completed_date=datetime.now(timezone.utc),
        ))
        db.session.add(MaintenanceSchedule(
            asset_id=asset_id,
            created_by_id=creator.id,
            title="Quarterly inspection",
            frequency="quarterly",
            next_due=date(2027, 1, 15),
            last_performed=date(2026, 10, 15),
            is_active=True,
        ))
        db.session.commit()

    response = admin_client.get(f"/reports/asset/pdf?asset_id={asset_id}")

    assert response.status_code == 200
    assert response.data.startswith(b"%PDF")
    content = " ".join(str(cell) for row in captured_tables for cell in row)
    assert "Synthetic holdout accuracy" in content
    assert "heuristic estimate" in content
    assert "Quarterly inspection" in content
    assert "Sensor condition warning" in content
    assert "Inspect pump" in content


def test_asset_pdf_requires_valid_asset(admin_client):
    assert admin_client.get("/reports/asset/pdf").status_code == 400
    assert admin_client.get("/reports/asset/pdf?asset_id=99999").status_code == 404


def test_asset_pdf_requires_login(client, app):
    asset_id = _asset_id(app)
    response = client.get(f"/reports/asset/pdf?asset_id={asset_id}")

    assert response.status_code == 302
    assert "/auth/login" in response.headers["Location"]
