"""Pytest fixtures for AssetGuard test suite."""
import pytest
from app import create_app, db as _db
from app.models.user import User, Role
from app.models.building import Building
from app.models.asset import Asset, AssetType, AssetStatus


@pytest.fixture(scope="session")
def app():
    app = create_app("testing")
    with app.app_context():
        _db.create_all()
        yield app
        _db.drop_all()


@pytest.fixture(scope="session")
def db(app):
    return _db


@pytest.fixture(scope="function", autouse=True)
def clean_db(db):
    """Wipe and re-seed tables before every test."""
    db.session.remove()
    # Delete in FK-safe order
    from app.models.work_order import WorkOrder
    from app.models.alert import AlertOccurrence
    from app.models.alert import Alert
    from app.models.sensor import SensorReading
    from app.models.prediction import Prediction
    WorkOrder.query.delete()
    AlertOccurrence.query.delete()
    Alert.query.delete()
    SensorReading.query.delete()
    Prediction.query.delete()
    Asset.query.delete()
    Building.query.delete()
    User.query.delete()
    db.session.commit()

    # Seed users
    admin = User(full_name="Test Admin", email="admin@test.com", role=Role.ADMIN)
    admin.set_password("Admin@1234")
    manager = User(full_name="Test Manager", email="manager@test.com", role=Role.MAINTENANCE_MANAGER)
    manager.set_password("Manager@1234")
    tech = User(full_name="Test Tech", email="tech@test.com", role=Role.TECHNICIAN)
    tech.set_password("Tech@1234")
    db.session.add_all([admin, manager, tech])
    db.session.commit()

    # Seed building + assets
    building = Building(building_name="Test Tower", building_code="TT-001", location="Floor 1")
    db.session.add(building)
    db.session.commit()
    asset = Asset(asset_name="Chiller 1", asset_code="CH-001", asset_type=AssetType.CHILLER,
                  operating_status=AssetStatus.HEALTHY, building_id=building.id)
    critical_asset = Asset(asset_name="Generator 1", asset_code="GEN-001", asset_type=AssetType.GENERATOR,
                           operating_status=AssetStatus.CRITICAL, building_id=building.id)
    db.session.add_all([asset, critical_asset])
    db.session.commit()
    yield


@pytest.fixture
def client(app):
    with app.test_client() as c:
        with app.app_context():
            yield c


def login(client, email, password, role):
    return client.post("/auth/login", data={"email": email, "password": password, "role": role},
                       follow_redirects=True)


@pytest.fixture
def admin_client(app):
    with app.test_client() as c:
        with app.app_context():
            login(c, "admin@test.com", "Admin@1234", "admin")
            yield c


@pytest.fixture
def manager_client(app):
    with app.test_client() as c:
        with app.app_context():
            login(c, "manager@test.com", "Manager@1234", "maintenance_manager")
            yield c


@pytest.fixture
def tech_client(app):
    with app.test_client() as c:
        with app.app_context():
            login(c, "tech@test.com", "Tech@1234", "technician")
            yield c
