from app import db
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.asset import Asset
from app.models.user import User
from app.models.work_order import WorkOrder, WorkOrderPriority, WorkOrderStatus


def _create_work_order(app, asset_code="CH-001"):
    with app.app_context():
        technician = User.query.filter_by(email="tech@test.com").one()
        creator = User.query.filter_by(email="admin@test.com").one()
        asset = Asset.query.filter_by(asset_code=asset_code).one()
        work_order = WorkOrder(
            title="Assigned inspection",
            asset_id=asset.id,
            priority=WorkOrderPriority.MEDIUM,
            status=WorkOrderStatus.IN_PROGRESS,
            assigned_to_id=technician.id,
            created_by_id=creator.id,
        )
        db.session.add(work_order)
        db.session.commit()
        return asset.id


def test_technician_counts_and_alert_list_use_assigned_assets(
    tech_client, app
):
    assigned_asset_id = _create_work_order(app)
    with app.app_context():
        unrelated_asset = Asset.query.filter_by(asset_code="GEN-001").one()
        db.session.add_all([
            Alert(
                asset_id=assigned_asset_id,
                title="Open warning on assigned asset",
                message="Vibration is elevated.",
                severity=AlertSeverity.HIGH,
                status=AlertStatus.OPEN,
            ),
            Alert(
                asset_id=assigned_asset_id,
                title="Acknowledged critical on assigned asset",
                message="A technician acknowledged this alert.",
                severity=AlertSeverity.CRITICAL,
                status=AlertStatus.ACKNOWLEDGED,
            ),
            Alert(
                asset_id=unrelated_asset.id,
                title="Other asset alert must stay private",
                message="Not assigned to this technician.",
                severity=AlertSeverity.CRITICAL,
                status=AlertStatus.OPEN,
            ),
        ])
        db.session.commit()

    response = tech_client.get("/main/dashboard")

    assert response.status_code == 200
    assert b"Total Assets in Your Work Orders" in response.data
    assert b"Critical Assigned Assets" in response.data
    assert b"Active Alerts on Your Assets" in response.data
    assert b"Alerts for My Assigned Assets" in response.data
    assert b"Assigned Assets" in response.data
    assert b"1" in response.data
    assert b"0" in response.data
    assert b"Open warning on assigned asset" in response.data
    assert b"Acknowledged critical on assigned asset" in response.data
    assert b"High" in response.data
    assert b"Critical" in response.data
    assert b"Open" in response.data
    assert b"Acknowledged" in response.data
    assert b"Other asset alert must stay private" not in response.data
    assert b"Generator 1" not in response.data


def test_technician_dashboard_shows_zero_counts_when_unassigned(
    tech_client,
):
    response = tech_client.get("/main/dashboard")

    assert response.status_code == 200
    assert b"Total Assets in Your Work Orders" in response.data
    assert b"Critical Assigned Assets" in response.data
    assert b"Active Alerts on Your Assets" in response.data
    assert b'<div class="stat-value">0</div>' in response.data
    assert b"No alerts yet." in response.data
    assert b"No work orders yet." in response.data
    assert b"Generator 1" not in response.data
