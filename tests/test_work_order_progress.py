import re
from datetime import datetime, timezone

from app import db
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.asset import Asset, AssetStatus
from app.models.user import User
from app.models.work_order import WorkOrder, WorkOrderPriority, WorkOrderStatus


def _create_work_order(app, assigned_email="tech@test.com"):
    with app.app_context():
        assigned_to = User.query.filter_by(email=assigned_email).one()
        creator = User.query.filter_by(email="admin@test.com").one()
        asset = Asset.query.filter_by(asset_code="CH-001").one()
        order = WorkOrder(
            title="Inspect chiller",
            description="Check the compressor.",
            asset_id=asset.id,
            priority=WorkOrderPriority.HIGH,
            status=WorkOrderStatus.OPEN,
            assigned_to_id=assigned_to.id,
            created_by_id=creator.id,
        )
        db.session.add(order)
        db.session.commit()
        return order.id


def _csrf_token(client, work_order_id):
    response = client.get(f"/work-orders/{work_order_id}")
    assert response.status_code == 200
    match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
    assert match
    return match.group(1).decode()


def test_assigned_technician_can_update_progress_without_admin_fields(
    tech_client, app
):
    work_order_id = _create_work_order(app)
    csrf_token = _csrf_token(tech_client, work_order_id)

    response = tech_client.post(
        f"/work-orders/{work_order_id}/progress",
        data={
            "csrf_token": csrf_token,
            "status": WorkOrderStatus.IN_PROGRESS,
            "notes": "Inspected the compressor.",
            "actual_hours": "2.5",
            "title": "Tampered title",
            "asset_id": "999",
            "priority": WorkOrderPriority.LOW,
            "assigned_to_id": "1",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"progress updated" in response.data
    with app.app_context():
        order = db.session.get(WorkOrder, work_order_id)
        assert order.status == WorkOrderStatus.IN_PROGRESS
        assert order.notes == "Inspected the compressor."
        assert order.actual_hours == 2.5
        assert order.title == "Inspect chiller"
        assert order.asset_id == Asset.query.filter_by(asset_code="CH-001").one().id
        assert order.priority == WorkOrderPriority.HIGH
        assert order.assigned_to_id == User.query.filter_by(email="tech@test.com").one().id
        assert order.completed_date is None


def test_assigned_technician_sees_update_progress_form(tech_client, app):
    work_order_id = _create_work_order(app)

    response = tech_client.get(f"/work-orders/{work_order_id}")

    assert response.status_code == 200
    assert b"Update Progress" in response.data
    assert b'name="csrf_token"' in response.data
    assert b'name="status"' in response.data
    assert b'name="actual_hours"' in response.data
    assert b'name="notes"' in response.data


def test_technician_cannot_update_another_users_work_order(tech_client, app):
    work_order_id = _create_work_order(app, assigned_email="manager@test.com")

    response = tech_client.post(
        f"/work-orders/{work_order_id}/progress",
        data={
            "status": WorkOrderStatus.IN_PROGRESS,
            "notes": "Unauthorized edit",
            "actual_hours": "4",
        },
    )

    assert response.status_code == 404
    with app.app_context():
        order = db.session.get(WorkOrder, work_order_id)
        assert order.status == WorkOrderStatus.OPEN
        assert order.notes is None
        assert order.actual_hours is None


def test_non_technician_cannot_use_progress_endpoint(manager_client, app):
    work_order_id = _create_work_order(app)

    response = manager_client.post(
        f"/work-orders/{work_order_id}/progress",
        data={"status": WorkOrderStatus.IN_PROGRESS},
    )

    assert response.status_code == 403


def test_technician_completion_records_timestamp(tech_client, app):
    work_order_id = _create_work_order(app)
    with app.app_context():
        order = db.session.get(WorkOrder, work_order_id)
        order.asset.operating_status = AssetStatus.CRITICAL
        db.session.add(Alert(
            asset_id=order.asset_id,
            title="Existing critical alert",
            message="Requires inspection.",
            severity=AlertSeverity.CRITICAL,
            status=AlertStatus.OPEN,
        ))
        db.session.commit()

    in_progress_token = _csrf_token(tech_client, work_order_id)
    tech_client.post(
        f"/work-orders/{work_order_id}/progress",
        data={
            "csrf_token": in_progress_token,
            "status": WorkOrderStatus.IN_PROGRESS,
            "notes": "Started work.",
            "actual_hours": "1",
        },
    )

    completed_token = _csrf_token(tech_client, work_order_id)
    before_completion = datetime.now(timezone.utc)
    response = tech_client.post(
        f"/work-orders/{work_order_id}/progress",
        data={
            "csrf_token": completed_token,
            "status": WorkOrderStatus.COMPLETED,
            "notes": "Work completed.",
            "actual_hours": "3.5",
        },
        follow_redirects=True,
    )
    after_completion = datetime.now(timezone.utc)

    assert response.status_code == 200
    with app.app_context():
        order = db.session.get(WorkOrder, work_order_id)
        assert order.status == WorkOrderStatus.COMPLETED
        assert order.completed_date is not None
        completed_at = order.completed_date.replace(tzinfo=timezone.utc)
        assert before_completion <= completed_at <= after_completion
        assert order.notes == "Work completed."
        assert order.actual_hours == 3.5
        assert order.asset.operating_status == AssetStatus.CRITICAL
        alert = Alert.query.filter_by(asset_id=order.asset_id).one()
        assert alert.status == AlertStatus.OPEN


def test_progress_rejects_bad_csrf_status_and_hours(tech_client, app):
    work_order_id = _create_work_order(app)
    endpoint = f"/work-orders/{work_order_id}/progress"
    csrf_token = _csrf_token(tech_client, work_order_id)

    assert tech_client.post(endpoint, data={"status": WorkOrderStatus.IN_PROGRESS}).status_code == 400
    assert tech_client.post(
        endpoint,
        data={"csrf_token": "invalid", "status": WorkOrderStatus.IN_PROGRESS},
    ).status_code == 400
    assert tech_client.post(
        endpoint,
        data={"csrf_token": csrf_token, "status": WorkOrderStatus.COMPLETED},
    ).status_code == 400

    csrf_token = _csrf_token(tech_client, work_order_id)
    assert tech_client.post(
        endpoint,
        data={
            "csrf_token": csrf_token,
            "status": WorkOrderStatus.OPEN,
            "actual_hours": "-1",
        },
    ).status_code == 400

    with app.app_context():
        order = db.session.get(WorkOrder, work_order_id)
        assert order.status == WorkOrderStatus.OPEN
        assert order.completed_date is None
