import re
from datetime import date

from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.models.alert import Alert, AlertOccurrence, AlertSeverity, AlertStatus
from app.models.asset import Asset, AssetStatus, AssetType
from app.models.maintenance import MaintenanceSchedule, MaintenanceFrequency
from app.models.sensor import Condition, DataSource, SensorReading
from app.models.user import Role, User
from app.models.work_order import WorkOrder, WorkOrderPriority, WorkOrderStatus


def _create_assignment(app, asset_id, technician_id):
    with app.app_context():
        admin = User.query.filter_by(role=Role.ADMIN).first()
        work_order = WorkOrder(
            title="Assigned inspection",
            asset_id=asset_id,
            assigned_to_id=technician_id,
            created_by_id=admin.id,
            status=WorkOrderStatus.OPEN,
            priority=WorkOrderPriority.MEDIUM,
        )
        db.session.add(work_order)
        db.session.commit()
        return work_order.id


def test_missing_secret_key_fails_closed(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    from app import create_app

    try:
        create_app("development")
    except RuntimeError as exc:
        assert "SECRET_KEY" in str(exc)
    else:
        raise AssertionError("Development app accepted a missing SECRET_KEY.")


def test_admin_setup_has_no_default_key(client, app, monkeypatch):
    monkeypatch.delenv("ADMIN_SETUP_KEY", raising=False)
    with app.app_context():
        User.query.filter_by(role=Role.ADMIN).delete()
        db.session.commit()

    response = client.post(
        "/auth/setup-admin",
        data={
            "full_name": "First Admin",
            "email": "first-admin@example.test",
            "password": "LongEnoughPassword123!",
            "confirm_password": "LongEnoughPassword123!",
            "setup_key": "assetguard-setup",
        },
    )
    assert response.status_code == 200
    assert b"Admin setup is disabled" in response.data
    with app.app_context():
        assert User.query.filter_by(email="first-admin@example.test").first() is None


def test_create_admin_cli_requires_and_hashes_supplied_password(app):
    result = app.test_cli_runner().invoke(
        args=["create-admin"],
        input=(
            "CLI Admin\n"
            "cli-admin@example.test\n"
            "LongRandomTestPassword123!\n"
            "LongRandomTestPassword123!\n"
        ),
    )
    assert result.exit_code == 0, result.output
    with app.app_context():
        admin = User.query.filter_by(email="cli-admin@example.test").first()
        assert admin is not None
        assert admin.role == Role.ADMIN
        assert admin.check_password("LongRandomTestPassword123!")
        assert "LongRandomTestPassword123!" not in admin.password_hash


def test_browser_post_requires_csrf_token(admin_client, app):
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        rejected = admin_client.post(
            "/assets/new",
            data={"asset_code": "CSRF-01", "asset_name": "No Token"},
        )
        assert rejected.status_code == 400

        page = admin_client.get("/assets/new")
        match = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)
        assert match
        accepted = admin_client.post(
            "/assets/new",
            data={
                "csrf_token": match.group(1).decode(),
                "asset_code": "CSRF-01",
                "asset_name": "Token Accepted",
                "asset_type": AssetType.CHILLER,
                "operating_status": AssetStatus.HEALTHY,
            },
        )
        assert accepted.status_code == 302
    finally:
        app.config["WTF_CSRF_ENABLED"] = False


def test_sensor_api_rejects_anonymous_requests(client):
    payload = {"asset_id": 1, "temperature": 22.0}
    anonymous = client.post("/sensors/api/ingest", json=payload)
    assert anonymous.status_code == 401
    assert anonymous.json["success"] is False
    assert anonymous.json["error"]["code"] == "unauthorized"


def test_sensor_api_rejects_technician_requests(tech_client):
    technician = tech_client.post(
        "/sensors/api/ingest",
        json={"asset_id": 1, "temperature": 22.0},
    )
    assert technician.status_code == 403


def test_manager_can_ingest_sensor_data(admin_client):
    manager = admin_client.post(
        "/sensors/api/ingest",
        json={"asset_id": 1, "temperature": 22.0},
    )
    assert manager.status_code == 201
    assert manager.json["success"] is True
    assert manager.json["created"] == 1


def test_sensor_api_requires_json_content_type(admin_client):
    response = admin_client.post(
        "/sensors/api/ingest",
        data='{"asset_id":1,"temperature":22}',
        content_type="text/plain",
    )
    assert response.status_code == 415
    assert response.json["success"] is False
    assert response.json["error"]["code"] == "unsupported_media_type"


def test_bearer_api_token_uses_an_active_operator(client, app, monkeypatch):
    monkeypatch.setitem(app.config, "API_AUTH_TOKEN", "t" * 48)
    response = client.post(
        "/sensors/api/ingest",
        headers={"Authorization": "Bearer " + ("t" * 48)},
        json={"asset_id": 1, "temperature": 110.0, "vibration": 5.0},
    )
    assert response.status_code == 201
    assert response.json["success"] is True
    with app.app_context():
        work_order = WorkOrder.query.filter_by(
            title="Inspect critical sensor condition"
        ).first()
        assert work_order is not None
        assert db.session.get(User, work_order.created_by_id).role in {
            Role.ADMIN,
            Role.MAINTENANCE_MANAGER,
        }


def test_prediction_api_rejects_anonymous_requests(client):
    payload = {"temperature": 20.0, "vibration": 1.0}
    assert client.post("/predictions/api/predict", json=payload).status_code == 401


def test_prediction_api_rejects_technician_requests(tech_client):
    payload = {"temperature": 20.0, "vibration": 1.0}
    assert tech_client.post("/predictions/api/predict", json=payload).status_code == 403


def test_health_check_does_not_expose_database_exception(client, monkeypatch):
    def fail_execute(statement):
        raise SQLAlchemyError("sensitive database path")

    monkeypatch.setattr(db.session, "execute", fail_execute)
    response = client.get("/api/health")
    assert response.status_code == 503
    assert response.json["success"] is False
    assert response.json["services"]["database"] == "unavailable"
    assert b"sensitive database path" not in response.data


def test_sensor_range_validation_uses_asset_type_and_overrides(admin_client, app):
    asset = Asset.query.filter_by(asset_code="CH-001").first()
    app.config["SENSOR_RANGES_JSON"] = '{"Chiller":{"temperature":[0,50]}}'
    try:
        rejected = admin_client.post(
            "/sensors/api/ingest",
            json={"asset_id": asset.id, "temperature": 51.0},
        )
        assert rejected.status_code == 400
        assert rejected.json["error"]["code"] == "validation_error"
        assert rejected.json["data"]["created"] == 0

        accepted = admin_client.post(
            "/sensors/api/ingest",
            json={"asset_id": asset.id, "temperature": 50.0},
        )
        assert accepted.status_code == 201
    finally:
        app.config["SENSOR_RANGES_JSON"] = ""


def test_unsupported_asset_type_rejected_server_side(admin_client):
    response = admin_client.post(
        "/assets/new",
        data={
            "asset_code": "BAD-TYPE",
            "asset_name": "Unsupported",
            "asset_type": "Unknown Machine",
            "operating_status": AssetStatus.HEALTHY,
        },
    )
    assert response.status_code == 400
    assert Asset.query.filter_by(asset_code="BAD-TYPE").first() is None


def test_work_order_assignment_must_target_an_active_technician(admin_client, app):
    with app.app_context():
        admin_id = User.query.filter_by(role=Role.ADMIN).first().id
        asset_id = Asset.query.filter_by(asset_code="CH-001").first().id
    response = admin_client.post(
        "/work-orders/new",
        data={
            "title": "Invalid assignment",
            "asset_id": asset_id,
            "priority": WorkOrderPriority.HIGH,
            "assigned_to_id": admin_id,
        },
    )
    assert response.status_code == 400
    with app.app_context():
        assert WorkOrder.query.filter_by(title="Invalid assignment").first() is None


def test_technician_cannot_view_or_modify_unassigned_alerts(tech_client, app):
    with app.app_context():
        asset = Asset.query.filter_by(asset_code="GEN-001").first()
        alert = Alert(
            title="Restricted",
            message="Not assigned",
            asset_id=asset.id,
            severity=AlertSeverity.HIGH,
            status=AlertStatus.OPEN,
        )
        db.session.add(alert)
        db.session.commit()
        alert_id = alert.id

    assert tech_client.get(f"/alerts/{alert_id}").status_code == 404
    assert tech_client.post(f"/alerts/{alert_id}/acknowledge").status_code == 404
    assert tech_client.post(f"/alerts/{alert_id}/resolve").status_code == 403


def test_technician_can_acknowledge_assigned_alert_but_not_resolve(
    tech_client, app
):
    with app.app_context():
        asset = Asset.query.filter_by(asset_code="CH-001").first()
        tech = User.query.filter_by(role=Role.TECHNICIAN).first()
        db.session.add(WorkOrder(
            title="Assigned chiller check",
            asset_id=asset.id,
            assigned_to_id=tech.id,
            created_by_id=User.query.filter_by(role=Role.ADMIN).first().id,
        ))
        alert = Alert(
            title="Assigned warning",
            message="Assigned issue",
            asset_id=asset.id,
            severity=AlertSeverity.HIGH,
            status=AlertStatus.OPEN,
        )
        db.session.add(alert)
        db.session.commit()
        alert_id = alert.id

    assert tech_client.post(f"/alerts/{alert_id}/acknowledge").status_code == 302
    assert tech_client.post(f"/alerts/{alert_id}/resolve").status_code == 403
    with app.app_context():
        assert db.session.get(Alert, alert_id).status == AlertStatus.ACKNOWLEDGED


def test_technician_cannot_complete_maintenance_schedule(tech_client, app):
    with app.app_context():
        asset = Asset.query.filter_by(asset_code="CH-001").first()
        manager = User.query.filter_by(role=Role.MAINTENANCE_MANAGER).first()
        schedule = MaintenanceSchedule(
            title="Quarterly inspection",
            frequency=MaintenanceFrequency.MONTHLY,
            next_due=date.today(),
            asset_id=asset.id,
            created_by_id=manager.id,
        )
        db.session.add(schedule)
        db.session.commit()
        schedule_id = schedule.id

    response = tech_client.post(f"/maintenance/{schedule_id}/complete")
    assert response.status_code == 403


def test_repeated_alerts_are_grouped_as_occurrences(admin_client, app):
    from app.predictions.automation import _record_condition_actions

    with app.app_context():
        asset = Asset.query.filter_by(asset_code="CH-001").first()
        admin = User.query.filter_by(role=Role.ADMIN).first()
        reading = SensorReading(
            asset_id=asset.id,
            data_source=DataSource.MANUAL,
            condition=Condition.WARNING,
            temperature=75.0,
        )
        db.session.add(reading)
        db.session.commit()

        _record_condition_actions(reading, admin.id, Condition.WARNING)
        _record_condition_actions(reading, admin.id, Condition.WARNING)

        active_alerts = Alert.query.filter_by(
            asset_id=asset.id,
            title="Sensor condition warning",
            status=AlertStatus.OPEN,
        ).all()
        assert len(active_alerts) == 1
        assert active_alerts[0].occurrence_count == 2
        assert AlertOccurrence.query.filter_by(alert_id=active_alerts[0].id).count() == 1


def test_init_and_demo_seed_are_idempotent_and_preserve_existing_users(app):
    runner = app.test_cli_runner()
    with app.app_context():
        existing_admin = User.query.filter_by(email="admin@test.com").first()
        existing_hash = existing_admin.password_hash

    assert runner.invoke(args=["init-db"]).exit_code == 0
    assert runner.invoke(args=["init-db"]).exit_code == 0
    first = runner.invoke(args=["seed-demo"])
    second = runner.invoke(args=["seed-demo"])
    assert first.exit_code == 0, first.output
    assert second.exit_code == 0, second.output

    with app.app_context():
        assert User.query.filter_by(email="admin@test.com").first().password_hash == existing_hash
        assert Asset.query.filter(Asset.asset_code.like("DEMO-%")).count() == 3
        assert SensorReading.query.filter_by(data_source=DataSource.DEMO).count() == 3
        assert User.query.filter(User.email.like("demo-%@example.invalid")).count() == 3
