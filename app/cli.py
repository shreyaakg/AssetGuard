import secrets
from datetime import datetime, timezone

import click

from app import db
from app.models.asset import Asset, AssetStatus, AssetType
from app.models.building import Building
from app.models.sensor import Condition, DataSource, SensorReading
from app.models.user import Role, User


@click.command("init-db")
def init_db_command():
    """Create missing tables without deleting or resetting existing records."""
    db.create_all()
    click.echo("Database tables are initialized; existing records were preserved.")


def _create_user(full_name, email, role):
    user = User.query.filter_by(email=email).first()
    if user:
        if user.role != role:
            db.session.rollback()
            raise click.ClickException(
                f"Existing demo account {email} has an unexpected role; it was not changed."
            )
        return user, None
    password = secrets.token_urlsafe(24)
    user = User(full_name=full_name, email=email, role=role)
    user.set_password(password)
    db.session.add(user)
    return user, password


@click.command("create-admin")
def create_admin_command():
    """Create an Admin with an interactively supplied password."""
    full_name = click.prompt("Admin full name").strip()
    email = click.prompt("Admin email").strip().lower()
    password = click.prompt("Admin password", hide_input=True, confirmation_prompt=True)
    if not full_name or "@" not in email or len(password) < 12:
        raise click.ClickException("Enter a name, valid email and password of at least 12 characters.")
    if User.query.filter_by(email=email).first():
        raise click.ClickException("That email address already exists.")
    user = User(full_name=full_name, email=email, role=Role.ADMIN)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    click.echo(f"Admin account created for {email}.")


@click.command("seed-demo")
def seed_demo_command():
    """Add repeatable demo users, buildings, assets and sensor examples."""
    db.create_all()
    users = [
        ("Demo Admin", "demo-admin@example.invalid", Role.ADMIN),
        ("Demo Maintenance Manager", "demo-manager@example.invalid", Role.MAINTENANCE_MANAGER),
        ("Demo Technician", "demo-technician@example.invalid", Role.TECHNICIAN),
    ]
    created_credentials = []
    created_users = []
    for full_name, email, role in users:
        user, password = _create_user(full_name, email, role)
        created_users.append(user)
        if password:
            created_credentials.append((email, password))

    building = Building.query.filter_by(building_code="DEMO-01").first()
    if building is None:
        building = Building(
            building_name="Nectar Demonstration Building",
            building_code="DEMO-01",
            location="Demonstration site",
        )
        db.session.add(building)
        db.session.flush()

    examples = [
        {
            "asset_code": "DEMO-CH-HEALTHY",
            "asset_name": "Demo Chiller - Healthy",
            "asset_type": AssetType.CHILLER,
            "status": AssetStatus.HEALTHY,
            "condition": Condition.NORMAL,
            "values": (22.0, 0.8, 450.0, 35.0, 18.5, 1200.0),
        },
        {
            "asset_code": "DEMO-PU-WARNING",
            "asset_name": "Demo Pump - Warning",
            "asset_type": AssetType.PUMP,
            "status": AssetStatus.WARNING,
            "condition": Condition.WARNING,
            "values": (76.0, 2.8, 650.0, 110.0, 70.0, 4200.0),
        },
        {
            "asset_code": "DEMO-GE-CRITICAL",
            "asset_name": "Demo Generator - Critical",
            "asset_type": AssetType.GENERATOR,
            "status": AssetStatus.CRITICAL,
            "condition": Condition.CRITICAL,
            "values": (110.0, 5.0, 850.0, 220.0, 250.0, 9000.0),
        },
    ]
    sensor_fields = (
        "temperature", "vibration", "pressure", "current",
        "power_consumption", "operating_hours",
    )
    for example in examples:
        asset = Asset.query.filter_by(asset_code=example["asset_code"]).first()
        created_asset = asset is None
        if asset is None:
            asset = Asset(
                asset_code=example["asset_code"],
                asset_name=example["asset_name"],
                asset_type=example["asset_type"],
                operating_status=example["status"],
                building_id=building.id,
            )
            db.session.add(asset)
            db.session.flush()

        reading = SensorReading.query.filter_by(
            asset_id=asset.id,
            data_source=DataSource.DEMO,
        ).first()
        if reading is None:
            reading = SensorReading(
                asset_id=asset.id,
                timestamp=datetime.now(timezone.utc),
                data_source=DataSource.DEMO,
                condition=example["condition"],
                **dict(zip(sensor_fields, example["values"])),
            )
            db.session.add(reading)
        if created_asset:
            asset.operating_status = example["status"]

    manager = next(user for user in created_users if user.role == Role.MAINTENANCE_MANAGER)
    technician = next(user for user in created_users if user.role == Role.TECHNICIAN)
    critical_asset = Asset.query.filter_by(asset_code="DEMO-GE-CRITICAL").first()
    if critical_asset is not None:
        from app.models.alert import Alert, AlertSeverity, AlertStatus
        from app.models.work_order import WorkOrder, WorkOrderPriority, WorkOrderStatus

        if not Alert.query.filter_by(
            asset_id=critical_asset.id,
            title="Demo critical sensor condition",
        ).first():
            db.session.add(Alert(
                asset_id=critical_asset.id,
                title="Demo critical sensor condition",
                message="Seeded critical reading for demonstration purposes.",
                severity=AlertSeverity.CRITICAL,
                status=AlertStatus.OPEN,
            ))
        if not WorkOrder.query.filter_by(
            asset_id=critical_asset.id,
            title="Review demo critical condition",
        ).first():
            db.session.add(WorkOrder(
                asset_id=critical_asset.id,
                title="Review demo critical condition",
                description="Demonstration work order; review the seeded critical reading.",
                priority=WorkOrderPriority.URGENT,
                status=WorkOrderStatus.OPEN,
                assigned_to_id=technician.id,
                created_by_id=manager.id,
            ))

    db.session.commit()
    click.echo("Demo records are ready. Existing records were not changed or removed.")
    if created_credentials:
        click.echo("New demo credentials (shown only once; change them after first login):")
        for email, password in created_credentials:
            click.echo(f"  {email}: {password}")
    else:
        click.echo("Demo users already existed; no passwords were reset.")


def register_cli(app):
    app.cli.add_command(init_db_command)
    app.cli.add_command(create_admin_command)
    app.cli.add_command(seed_demo_command)
