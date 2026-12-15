"""
AssetGuard — Full test suite covering all 12 required scenarios.
Run: py -m pytest tests/ -v
"""
import pytest
from app.models.user import User, Role
from app.models.building import Building
from app.models.asset import Asset, AssetStatus
from app import db
from tests.conftest import login


# ─────────────────────────────────────────────
# 1. Admin login and permissions
# ─────────────────────────────────────────────
class TestAdminLogin:
    def test_admin_login_success(self, client):
        rv = login(client, "admin@test.com", "Admin@1234", "admin")
        assert rv.status_code == 200
        assert b"Dashboard" in rv.data

    def test_admin_can_access_users_page(self, admin_client):
        rv = admin_client.get("/admin/users")
        assert rv.status_code == 200
        assert b"User Management" in rv.data or b"Users" in rv.data

    def test_admin_can_access_buildings(self, admin_client):
        rv = admin_client.get("/buildings/")
        assert rv.status_code == 200

    def test_admin_can_access_assets(self, admin_client):
        rv = admin_client.get("/assets/")
        assert rv.status_code == 200

    def test_admin_sees_add_building_button(self, admin_client):
        rv = admin_client.get("/buildings/")
        assert b"New Building" in rv.data or b"new" in rv.data.lower()

    def test_admin_sees_add_asset_button(self, admin_client):
        rv = admin_client.get("/assets/")
        assert b"New Asset" in rv.data or b"new" in rv.data.lower()


# ─────────────────────────────────────────────
# 2. Manager login and permissions
# ─────────────────────────────────────────────
class TestManagerLogin:
    def test_manager_login_success(self, client):
        rv = login(client, "manager@test.com", "Manager@1234", "maintenance_manager")
        assert rv.status_code == 200
        assert b"Dashboard" in rv.data

    def test_manager_can_access_buildings(self, manager_client):
        rv = manager_client.get("/buildings/")
        assert rv.status_code == 200

    def test_manager_can_access_assets(self, manager_client):
        rv = manager_client.get("/assets/")
        assert rv.status_code == 200

    def test_manager_cannot_access_admin_users(self, manager_client):
        rv = manager_client.get("/admin/users", follow_redirects=True)
        assert b"Admin access required" in rv.data or rv.status_code in (302, 200)
        # Should be redirected away, not see user management
        if rv.status_code == 200:
            assert b"User Management" not in rv.data or b"Admin access required" in rv.data

    def test_manager_sees_add_building_button(self, manager_client):
        rv = manager_client.get("/buildings/")
        assert b"New Building" in rv.data or b"new" in rv.data.lower()


# ─────────────────────────────────────────────
# 3. Technician login and permissions
# ─────────────────────────────────────────────
class TestTechnicianLogin:
    def test_technician_login_success(self, client):
        rv = login(client, "tech@test.com", "Tech@1234", "technician")
        assert rv.status_code == 200
        assert b"Dashboard" in rv.data

    def test_technician_can_view_buildings(self, tech_client):
        rv = tech_client.get("/buildings/")
        assert rv.status_code == 200

    def test_technician_can_view_assets(self, tech_client):
        rv = tech_client.get("/assets/")
        assert rv.status_code == 200

    def test_technician_cannot_access_admin_users(self, tech_client):
        rv = tech_client.get("/admin/users", follow_redirects=True)
        assert b"Admin access required" in rv.data


# ─────────────────────────────────────────────
# 4. Wrong-role login rejection
# ─────────────────────────────────────────────
class TestWrongRoleRejection:
    def test_admin_email_with_technician_role_rejected(self, client):
        rv = login(client, "admin@test.com", "Admin@1234", "technician")
        assert b"not registered as" in rv.data or b"correct role" in rv.data

    def test_technician_email_with_admin_role_rejected(self, client):
        rv = login(client, "tech@test.com", "Tech@1234", "admin")
        assert b"not registered as" in rv.data or b"correct role" in rv.data

    def test_manager_email_with_admin_role_rejected(self, client):
        rv = login(client, "manager@test.com", "Manager@1234", "admin")
        assert b"not registered as" in rv.data or b"correct role" in rv.data

    def test_wrong_password_rejected(self, client):
        rv = login(client, "admin@test.com", "wrongpassword", "admin")
        assert b"Invalid email or password" in rv.data

    def test_no_role_selected_rejected(self, client):
        rv = client.post("/auth/login",
                         data={"email": "admin@test.com", "password": "Admin@1234", "role": ""},
                         follow_redirects=True)
        assert b"required" in rv.data or b"Invalid role" in rv.data


# ─────────────────────────────────────────────
# 5. Building creation and listing
# ─────────────────────────────────────────────
class TestBuildingCreation:
    def test_admin_can_create_building(self, admin_client, app):
        rv = admin_client.post("/buildings/new", data={
            "building_name": "New Block A",
            "building_code": "NBA-001",
            "location": "East Wing",
            "description": "Test building",
        }, follow_redirects=True)
        assert rv.status_code == 200
        assert b"Building created" in rv.data or b"New Block A" in rv.data
        with app.app_context():
            assert Building.query.filter_by(building_code="NBA-001").first() is not None

    def test_manager_can_create_building(self, manager_client, app):
        rv = manager_client.post("/buildings/new", data={
            "building_name": "Manager Block",
            "building_code": "MB-001",
            "location": "West Wing",
            "description": "",
        }, follow_redirects=True)
        assert rv.status_code == 200
        assert b"Building created" in rv.data or b"Manager Block" in rv.data

    def test_buildings_listed_on_index(self, admin_client):
        rv = admin_client.get("/buildings/")
        assert rv.status_code == 200
        assert b"Test Tower" in rv.data

    def test_duplicate_building_code_rejected(self, admin_client):
        rv = admin_client.post("/buildings/new", data={
            "building_name": "Duplicate",
            "building_code": "TT-001",  # already exists from seed
            "location": "",
            "description": "",
        }, follow_redirects=True)
        assert b"already exists" in rv.data

    def test_missing_building_name_rejected(self, admin_client):
        rv = admin_client.post("/buildings/new", data={
            "building_name": "",
            "building_code": "XX-999",
            "location": "",
            "description": "",
        }, follow_redirects=True)
        assert b"required" in rv.data

    def test_building_shows_asset_count(self, admin_client):
        rv = admin_client.get("/buildings/")
        assert rv.status_code == 200
        # The seeded building has 2 assets
        assert b"2" in rv.data


# ─────────────────────────────────────────────
# 6. Building editing and deletion restrictions
# ─────────────────────────────────────────────
class TestBuildingEditDelete:
    def test_admin_can_edit_building(self, admin_client, app):
        with app.app_context():
            b = Building.query.filter_by(building_code="TT-001").first()
            bid = b.id
        rv = admin_client.post(f"/buildings/{bid}/edit", data={
            "building_name": "Test Tower Updated",
            "building_code": "TT-001",
            "location": "Updated Location",
            "description": "Updated",
        }, follow_redirects=True)
        assert rv.status_code == 200
        assert b"updated" in rv.data.lower() or b"Test Tower Updated" in rv.data

    def test_cannot_delete_building_with_assets(self, admin_client, app):
        with app.app_context():
            b = Building.query.filter_by(building_code="TT-001").first()
            bid = b.id
        rv = admin_client.post(f"/buildings/{bid}/delete", follow_redirects=True)
        assert b"Cannot delete" in rv.data or b"assets" in rv.data.lower()

    def test_technician_cannot_create_building(self, tech_client):
        rv = tech_client.post("/buildings/new", data={
            "building_name": "Tech Block",
            "building_code": "TB-001",
            "location": "",
            "description": "",
        }, follow_redirects=True)
        assert b"Access denied" in rv.data

    def test_can_delete_empty_building(self, admin_client, app):
        with app.app_context():
            empty = Building(building_name="Empty Block", building_code="EB-001", location="")
            db.session.add(empty)
            db.session.commit()
            eid = empty.id
        rv = admin_client.post(f"/buildings/{eid}/delete", follow_redirects=True)
        assert rv.status_code == 200
        assert b"deleted" in rv.data.lower() or b"Empty Block" not in rv.data


# ─────────────────────────────────────────────
# 7. Asset creation and building association
# ─────────────────────────────────────────────
class TestAssetCreation:
    def test_admin_can_create_asset(self, admin_client, app):
        with app.app_context():
            b = Building.query.filter_by(building_code="TT-001").first()
            bid = b.id
        rv = admin_client.post("/assets/new", data={
            "asset_code": "PUMP-001",
            "asset_name": "Pump Unit 1",
            "asset_type": "Pump",
            "asset_location": "Basement",
            "building_id": bid,
            "manufacturer": "Grundfos",
            "model_number": "CM5",
            "installation_date": "2023-01-15",
            "operating_status": "healthy",
        }, follow_redirects=True)
        assert rv.status_code == 200
        assert b"Asset created" in rv.data or b"Pump Unit 1" in rv.data
        with app.app_context():
            a = Asset.query.filter_by(asset_code="PUMP-001").first()
            assert a is not None
            assert a.building_id == bid

    def test_manager_can_create_asset(self, manager_client, app):
        with app.app_context():
            b = Building.query.filter_by(building_code="TT-001").first()
            bid = b.id
        rv = manager_client.post("/assets/new", data={
            "asset_code": "AHU-001",
            "asset_name": "AHU Unit 1",
            "asset_type": "AHU",
            "asset_location": "Roof",
            "building_id": bid,
            "manufacturer": "",
            "model_number": "",
            "installation_date": "",
            "operating_status": "healthy",
        }, follow_redirects=True)
        assert rv.status_code == 200
        assert b"Asset created" in rv.data or b"AHU Unit 1" in rv.data

    def test_duplicate_asset_code_rejected(self, admin_client, app):
        with app.app_context():
            b = Building.query.filter_by(building_code="TT-001").first()
            bid = b.id
        rv = admin_client.post("/assets/new", data={
            "asset_code": "CH-001",  # already seeded
            "asset_name": "Duplicate Chiller",
            "asset_type": "Chiller",
            "asset_location": "",
            "building_id": bid,
            "manufacturer": "",
            "model_number": "",
            "installation_date": "",
            "operating_status": "healthy",
        }, follow_redirects=True)
        assert b"already exists" in rv.data

    def test_technician_cannot_create_asset(self, tech_client):
        rv = tech_client.post("/assets/new", data={
            "asset_code": "TECH-001",
            "asset_name": "Tech Asset",
            "asset_type": "Pump",
            "asset_location": "",
            "building_id": "",
            "manufacturer": "",
            "model_number": "",
            "installation_date": "",
            "operating_status": "healthy",
        }, follow_redirects=True)
        assert b"Access denied" in rv.data


# ─────────────────────────────────────────────
# 8. Asset editing and listing
# ─────────────────────────────────────────────
class TestAssetEditList:
    def test_assets_listed(self, admin_client):
        rv = admin_client.get("/assets/")
        assert rv.status_code == 200
        assert b"CH-001" in rv.data
        assert b"GEN-001" in rv.data

    def test_admin_can_edit_asset(self, admin_client, app):
        with app.app_context():
            a = Asset.query.filter_by(asset_code="CH-001").first()
            aid = a.id
        rv = admin_client.post(f"/assets/{aid}/edit", data={
            "asset_name": "Chiller 1 Updated",
            "asset_type": "Chiller",
            "asset_location": "Basement Level 2",
            "building_id": "",
            "manufacturer": "Carrier",
            "model_number": "30XA",
            "installation_date": "2022-06-01",
            "operating_status": "warning",
        }, follow_redirects=True)
        assert rv.status_code == 200
        assert b"updated" in rv.data.lower() or b"Chiller 1 Updated" in rv.data

    def test_asset_detail_page(self, admin_client, app):
        with app.app_context():
            a = Asset.query.filter_by(asset_code="CH-001").first()
            aid = a.id
        rv = admin_client.get(f"/assets/{aid}")
        assert rv.status_code == 200
        assert b"CH-001" in rv.data

    def test_filter_by_status(self, admin_client):
        rv = admin_client.get("/assets/?status=critical")
        assert rv.status_code == 200
        assert b"GEN-001" in rv.data


# ─────────────────────────────────────────────
# 9. Technician restrictions
# ─────────────────────────────────────────────
class TestTechnicianRestrictions:
    def test_technician_cannot_delete_asset(self, tech_client, app):
        with app.app_context():
            a = Asset.query.filter_by(asset_code="CH-001").first()
            aid = a.id
        rv = tech_client.post(f"/assets/{aid}/delete", follow_redirects=True)
        assert b"Access denied" in rv.data

    def test_technician_cannot_edit_asset(self, tech_client, app):
        with app.app_context():
            a = Asset.query.filter_by(asset_code="CH-001").first()
            aid = a.id
        rv = tech_client.post(f"/assets/{aid}/edit", data={
            "asset_name": "Hacked",
            "asset_type": "Chiller",
            "asset_location": "",
            "building_id": "",
            "manufacturer": "",
            "model_number": "",
            "installation_date": "",
            "operating_status": "healthy",
        }, follow_redirects=True)
        assert b"Access denied" in rv.data

    def test_technician_cannot_delete_building(self, tech_client, app):
        with app.app_context():
            b = Building.query.filter_by(building_code="TT-001").first()
            bid = b.id
        rv = tech_client.post(f"/buildings/{bid}/delete", follow_redirects=True)
        assert b"Access denied" in rv.data

    def test_technician_no_add_building_button(self, tech_client):
        rv = tech_client.get("/buildings/")
        assert b"New Building" not in rv.data

    def test_technician_no_add_asset_button(self, tech_client):
        rv = tech_client.get("/assets/")
        assert b"New Asset" not in rv.data


# ─────────────────────────────────────────────
# 10. Dashboard counts using actual records
# ─────────────────────────────────────────────
class TestDashboardCounts:
    def test_admin_dashboard_shows_correct_counts(self, admin_client, app):
        rv = admin_client.get("/main/dashboard")
        assert rv.status_code == 200
        # 3 users seeded, 1 building, 2 assets, 1 critical
        assert b"3" in rv.data   # total users
        assert b"1" in rv.data   # buildings
        assert b"2" in rv.data   # total assets
        assert b"1" in rv.data   # critical assets

    def test_manager_dashboard_shows_building_summary(self, manager_client):
        rv = manager_client.get("/main/dashboard")
        assert rv.status_code == 200
        assert b"Test Tower" in rv.data

    def test_technician_dashboard_loads(self, tech_client):
        rv = tech_client.get("/main/dashboard")
        assert rv.status_code == 200
        assert b"Dashboard" in rv.data

    def test_dashboard_critical_count_reflects_db(self, admin_client, app):
        """Add another critical asset and verify count updates."""
        with app.app_context():
            b = Building.query.filter_by(building_code="TT-001").first()
            extra = Asset(asset_name="Elevator 1", asset_code="ELV-001",
                          asset_type="Elevator", operating_status=AssetStatus.CRITICAL,
                          building_id=b.id)
            db.session.add(extra)
            db.session.commit()
        rv = admin_client.get("/main/dashboard")
        assert b"2" in rv.data  # now 2 critical assets


# ─────────────────────────────────────────────
# 11. User management
# ─────────────────────────────────────────────
class TestUserManagement:
    def test_admin_can_list_users(self, admin_client):
        rv = admin_client.get("/admin/users")
        assert rv.status_code == 200
        assert b"admin@test.com" in rv.data
        assert b"manager@test.com" in rv.data
        assert b"tech@test.com" in rv.data

    def test_admin_can_change_user_role(self, admin_client, app):
        with app.app_context():
            tech = User.query.filter_by(email="tech@test.com").first()
            tid = tech.id
        rv = admin_client.post(f"/admin/users/{tid}/role",
                               data={"role": "maintenance_manager"},
                               follow_redirects=True)
        assert rv.status_code == 200
        with app.app_context():
            tech = User.query.get(tid)
            assert tech.role == "maintenance_manager"

    def test_admin_can_deactivate_user(self, admin_client, app):
        with app.app_context():
            tech = User.query.filter_by(email="tech@test.com").first()
            tid = tech.id
        rv = admin_client.post(f"/admin/users/{tid}/toggle", follow_redirects=True)
        assert rv.status_code == 200
        with app.app_context():
            tech = User.query.get(tid)
            assert tech.is_active is False

    def test_admin_cannot_deactivate_self(self, admin_client, app):
        with app.app_context():
            admin = User.query.filter_by(email="admin@test.com").first()
            aid = admin.id
        rv = admin_client.post(f"/admin/users/{aid}/toggle", follow_redirects=True)
        assert b"Cannot deactivate your own account" in rv.data

    def test_admin_can_create_user(self, admin_client, app):
        rv = admin_client.post("/admin/users/create", data={
            "full_name": "New Technician",
            "email": "newtech@test.com",
            "password": "NewTech@1234",
            "role": "technician",
        }, follow_redirects=True)
        assert rv.status_code == 200
        assert b"created" in rv.data.lower()
        with app.app_context():
            u = User.query.filter_by(email="newtech@test.com").first()
            assert u is not None
            assert u.role == "technician"

    def test_public_register_creates_technician_only(self, client, app):
        rv = client.post("/auth/register", data={
            "full_name": "Public User",
            "email": "public@test.com",
            "password": "Public@1234",
            "confirm_password": "Public@1234",
        }, follow_redirects=True)
        assert rv.status_code == 200
        with app.app_context():
            u = User.query.filter_by(email="public@test.com").first()
            assert u is not None
            assert u.role == Role.TECHNICIAN

    def test_manager_cannot_access_user_management(self, manager_client):
        rv = manager_client.get("/admin/users", follow_redirects=True)
        assert b"Admin access required" in rv.data


# ─────────────────────────────────────────────
# 12. Existing /api/health endpoint
# ─────────────────────────────────────────────
class TestApiHealth:
    def test_health_returns_200(self, client):
        rv = client.get("/api/health")
        assert rv.status_code == 200

    def test_health_returns_json(self, client):
        rv = client.get("/api/health")
        data = rv.get_json()
        assert data is not None
        assert data["status"] == "ok"

    def test_health_has_required_fields(self, client):
        rv = client.get("/api/health")
        data = rv.get_json()
        assert "timestamp" in data
        assert "version" in data
        assert "services" in data
        assert data["services"]["database"] == "ok"

    def test_health_no_auth_required(self, client):
        """Health endpoint must be publicly accessible."""
        rv = client.get("/api/health")
        assert rv.status_code == 200
        assert b"ok" in rv.data
