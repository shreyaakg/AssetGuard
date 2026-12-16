"""
Focused tests for the Sensor Data Ingestion and Simulator module.
Covers: API ingestion, CSV upload, simulator, and validation edge-cases.
Run: .\\venv\\Scripts\\python.exe -m pytest tests/test_sensors.py -v
"""
import io
import csv
import json
from datetime import datetime, timezone, timedelta

import pytest

from app import db
from app.models.asset import Asset, AssetType, AssetStatus
from app.models.sensor import SensorReading, DataSource, Condition
from tests.conftest import login


# ── helpers ───────────────────────────────────────────────────────────────────

def _asset_id(app, code="CH-001"):
    with app.app_context():
        return Asset.query.filter_by(asset_code=code).first().id


def _now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def _make_csv(rows: list[dict]) -> bytes:
    """Build a CSV bytes object from a list of row dicts."""
    fields = ["asset_id", "timestamp", "temperature", "vibration",
              "pressure", "current", "power_consumption", "operating_hours"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    for row in rows:
        w.writerow(row)
    return buf.getvalue().encode()


# ── 13. API ingestion ─────────────────────────────────────────────────────────

class TestApiIngestion:
    def test_ingest_single_reading(self, admin_client, app):
        aid = _asset_id(app)
        rv = admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": aid, "temperature": 22.5,
                             "vibration": 0.8, "pressure": 450.0,
                             "current": 35.0, "timestamp": _now_iso()}),
            content_type="application/json",
        )
        assert rv.status_code == 201
        data = rv.get_json()
        assert data["created"] == 1
        with app.app_context():
            assert SensorReading.query.filter_by(asset_id=aid).count() == 1

    def test_ingest_bulk_readings(self, admin_client, app):
        aid = _asset_id(app)
        payload = [
            {"asset_id": aid, "temperature": 20.0, "vibration": 0.5, "timestamp": _now_iso()},
            {"asset_id": aid, "temperature": 21.0, "vibration": 0.6, "timestamp": _now_iso()},
            {"asset_id": aid, "temperature": 22.0, "vibration": 0.7, "timestamp": _now_iso()},
        ]
        rv = admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps(payload),
            content_type="application/json",
        )
        assert rv.status_code == 201
        assert rv.get_json()["created"] == 3

    def test_ingest_sets_data_source_api(self, admin_client, app):
        aid = _asset_id(app)
        admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": aid, "temperature": 25.0, "timestamp": _now_iso()}),
            content_type="application/json",
        )
        with app.app_context():
            r = SensorReading.query.filter_by(asset_id=aid).first()
            assert r.data_source == DataSource.API

    def test_ingest_condition_normal(self, admin_client, app):
        aid = _asset_id(app)
        admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": aid, "temperature": 22.0,
                             "vibration": 0.5, "timestamp": _now_iso()}),
            content_type="application/json",
        )
        with app.app_context():
            r = SensorReading.query.filter_by(asset_id=aid).first()
            assert r.condition == Condition.NORMAL

    def test_ingest_condition_critical_high_temp(self, admin_client, app):
        aid = _asset_id(app)
        admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": aid, "temperature": 110.0, "timestamp": _now_iso()}),
            content_type="application/json",
        )
        with app.app_context():
            r = SensorReading.query.filter_by(asset_id=aid).first()
            assert r.condition == Condition.CRITICAL

    def test_ingest_condition_warning_vibration(self, admin_client, app):
        aid = _asset_id(app)
        admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": aid, "vibration": 3.0, "timestamp": _now_iso()}),
            content_type="application/json",
        )
        with app.app_context():
            r = SensorReading.query.filter_by(asset_id=aid).first()
            assert r.condition == Condition.WARNING

    def test_ingest_unauthenticated_rejected(self, client):
        rv = client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": 1, "temperature": 22.0}),
            content_type="application/json",
        )
        # Must redirect to login (302) or return 401, never 201
        assert rv.status_code in (302, 401)

    def test_ingest_no_body_returns_400(self, admin_client):
        rv = admin_client.post("/sensors/api/ingest", content_type="application/json")
        assert rv.status_code == 400

    def test_ingest_partial_errors_reported(self, admin_client, app):
        aid = _asset_id(app)
        payload = [
            {"asset_id": aid, "temperature": 20.0, "timestamp": _now_iso()},   # valid
            {"asset_id": 99999, "temperature": 20.0, "timestamp": _now_iso()}, # unknown asset
        ]
        rv = admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps(payload),
            content_type="application/json",
        )
        data = rv.get_json()
        assert data["created"] == 1
        assert len(data["errors"]) == 1

    def test_ingest_all_sensor_fields(self, admin_client, app):
        aid = _asset_id(app)
        values = {
            "temperature": 22.5,
            "vibration": 0.8,
            "pressure": 450.0,
            "current": 35.0,
            "power_consumption": 18.5,
            "operating_hours": 1200,
        }
        rv = admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": aid, **values, "timestamp": _now_iso()}),
            content_type="application/json",
        )
        assert rv.status_code == 201
        with app.app_context():
            reading = SensorReading.query.filter_by(asset_id=aid).one()
            assert {field: getattr(reading, field) for field in values} == values

    @pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "1e999"])
    def test_ingest_rejects_non_finite_values(self, admin_client, app, value):
        aid = _asset_id(app)
        rv = admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": aid, "temperature": value}),
            content_type="application/json",
        )
        assert rv.status_code == 400
        assert rv.get_json()["created"] == 0

    def test_ingest_rejects_non_object_records(self, admin_client):
        rv = admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps([42]),
            content_type="application/json",
        )
        assert rv.status_code == 400
        assert rv.get_json()["created"] == 0
        assert "object" in rv.get_json()["errors"][0]["error"].lower()


# ── 14. CSV upload ────────────────────────────────────────────────────────────

class TestCsvUpload:
    def test_csv_upload_valid_file(self, admin_client, app):
        aid = _asset_id(app)
        csv_bytes = _make_csv([
            {"asset_id": aid, "timestamp": _now_iso(), "temperature": 22.5,
             "vibration": 0.8, "pressure": 450.0, "current": 35.0,
             "power_consumption": 18.5, "operating_hours": 1200},
        ])
        rv = admin_client.post(
            "/sensors/upload",
            data={"csv_file": (io.BytesIO(csv_bytes), "readings.csv")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        assert rv.status_code == 200
        assert b"1 reading" in rv.data
        with app.app_context():
            assert SensorReading.query.filter_by(asset_id=aid).count() == 1

    def test_csv_upload_multiple_rows(self, admin_client, app):
        aid = _asset_id(app)
        rows = [
            {"asset_id": aid, "timestamp": _now_iso(), "temperature": str(20 + i),
             "vibration": "0.5", "pressure": "", "current": "",
             "power_consumption": "", "operating_hours": ""}
            for i in range(5)
        ]
        csv_bytes = _make_csv(rows)
        rv = admin_client.post(
            "/sensors/upload",
            data={"csv_file": (io.BytesIO(csv_bytes), "readings.csv")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        assert rv.status_code == 200
        assert b"5 reading" in rv.data

    def test_csv_upload_sets_source_csv(self, admin_client, app):
        aid = _asset_id(app)
        csv_bytes = _make_csv([
            {"asset_id": aid, "timestamp": _now_iso(), "temperature": "25.0",
             "vibration": "", "pressure": "", "current": "",
             "power_consumption": "", "operating_hours": ""},
        ])
        admin_client.post(
            "/sensors/upload",
            data={"csv_file": (io.BytesIO(csv_bytes), "r.csv")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        with app.app_context():
            r = SensorReading.query.filter_by(asset_id=aid).first()
            assert r.data_source == DataSource.CSV

    def test_csv_upload_no_file_rejected(self, admin_client):
        rv = admin_client.post(
            "/sensors/upload",
            data={},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        assert b"No file" in rv.data

    def test_csv_upload_missing_asset_id_header_rejected(self, admin_client):
        rv = admin_client.post(
            "/sensors/upload",
            data={"csv_file": (io.BytesIO(b"temperature\n22.5\n"), "readings.csv")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        assert b"asset_id column" in rv.data

    def test_csv_upload_invalid_encoding_rejected(self, admin_client):
        rv = admin_client.post(
            "/sensors/upload",
            data={"csv_file": (io.BytesIO(b"\xff\xfe"), "readings.csv")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        assert rv.status_code == 200
        assert b"UTF-8" in rv.data

    def test_csv_upload_bad_row_skipped_good_row_saved(self, admin_client, app):
        aid = _asset_id(app)
        csv_bytes = _make_csv([
            {"asset_id": aid,    "timestamp": _now_iso(), "temperature": "22.0",
             "vibration": "", "pressure": "", "current": "",
             "power_consumption": "", "operating_hours": ""},          # valid
            {"asset_id": 99999,  "timestamp": _now_iso(), "temperature": "22.0",
             "vibration": "", "pressure": "", "current": "",
             "power_consumption": "", "operating_hours": ""},          # unknown asset
        ])
        rv = admin_client.post(
            "/sensors/upload",
            data={"csv_file": (io.BytesIO(csv_bytes), "r.csv")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        assert b"1 reading" in rv.data
        with app.app_context():
            assert SensorReading.query.filter_by(asset_id=aid).count() == 1

    def test_sample_csv_download(self, admin_client):
        rv = admin_client.get("/sensors/sample-csv")
        assert rv.status_code == 200
        assert rv.content_type == "text/csv; charset=utf-8" or "text/csv" in rv.content_type
        # Header row must contain all expected fields
        header_line = rv.data.decode().splitlines()[0]
        for field in ["asset_id", "timestamp", "temperature", "vibration",
                      "pressure", "current", "power_consumption", "operating_hours"]:
            assert field in header_line
        rows = list(csv.DictReader(io.StringIO(rv.data.decode())))
        assert len(rows) == 2
        assert float(rows[0]["temperature"]) <= 100
        assert float(rows[0]["vibration"]) <= 4
        assert float(rows[1]["temperature"]) > 100


# ── 15. Simulator ─────────────────────────────────────────────────────────────

class TestSimulator:
    def test_simulate_normal_mode(self, admin_client, app):
        aid = _asset_id(app)
        rv = admin_client.post(
            "/sensors/simulate",
            data={"asset_id": aid, "mode": "normal", "count": "5"},
            follow_redirects=True,
        )
        assert rv.status_code == 200
        assert b"5 simulated" in rv.data
        with app.app_context():
            assert SensorReading.query.filter_by(asset_id=aid).count() == 5

    def test_simulate_warning_mode(self, admin_client, app):
        aid = _asset_id(app)
        admin_client.post(
            "/sensors/simulate",
            data={"asset_id": aid, "mode": "warning", "count": "3"},
            follow_redirects=True,
        )
        with app.app_context():
            readings = SensorReading.query.filter_by(asset_id=aid).all()
            assert all(r.condition == Condition.WARNING for r in readings)

    def test_simulate_critical_mode(self, admin_client, app):
        aid = _asset_id(app)
        admin_client.post(
            "/sensors/simulate",
            data={"asset_id": aid, "mode": "critical", "count": "3"},
            follow_redirects=True,
        )
        with app.app_context():
            readings = SensorReading.query.filter_by(asset_id=aid).all()
            assert all(r.condition == Condition.CRITICAL for r in readings)

    def test_simulate_sets_source_simulator(self, admin_client, app):
        aid = _asset_id(app)
        admin_client.post(
            "/sensors/simulate",
            data={"asset_id": aid, "mode": "normal", "count": "1"},
            follow_redirects=True,
        )
        with app.app_context():
            r = SensorReading.query.filter_by(asset_id=aid).first()
            assert r.data_source == DataSource.SIMULATOR

    def test_simulate_saves_all_sensor_fields(self, admin_client, app):
        aid = _asset_id(app)
        rv = admin_client.post(
            "/sensors/simulate",
            data={"asset_id": aid, "mode": "normal", "count": "1"},
            follow_redirects=True,
        )
        assert rv.status_code == 200
        fields = ["temperature", "vibration", "pressure", "current",
                  "power_consumption", "operating_hours"]
        with app.app_context():
            reading = SensorReading.query.filter_by(asset_id=aid).one()
            assert all(getattr(reading, field) is not None for field in fields)
            assert reading.condition == Condition.NORMAL

    def test_simulate_generator_asset(self, admin_client, app):
        aid = _asset_id(app, code="GEN-001")
        rv = admin_client.post(
            "/sensors/simulate",
            data={"asset_id": aid, "mode": "normal", "count": "4"},
            follow_redirects=True,
        )
        assert rv.status_code == 200
        with app.app_context():
            assert SensorReading.query.filter_by(asset_id=aid).count() == 4

    def test_simulate_count_zero_rejected(self, admin_client, app):
        aid = _asset_id(app)
        rv = admin_client.post(
            "/sensors/simulate",
            data={"asset_id": aid, "mode": "normal", "count": "0"},
            follow_redirects=True,
        )
        assert b"between 1 and 200" in rv.data

    def test_simulate_count_over_limit_rejected(self, admin_client, app):
        aid = _asset_id(app)
        rv = admin_client.post(
            "/sensors/simulate",
            data={"asset_id": aid, "mode": "normal", "count": "201"},
            follow_redirects=True,
        )
        assert b"between 1 and 200" in rv.data

    def test_simulate_no_asset_rejected(self, admin_client):
        rv = admin_client.post(
            "/sensors/simulate",
            data={"asset_id": "", "mode": "normal", "count": "5"},
            follow_redirects=True,
        )
        assert b"select an asset" in rv.data.lower() or b"Please select" in rv.data

    def test_simulate_invalid_mode_rejected(self, admin_client, app):
        aid = _asset_id(app)
        rv = admin_client.post(
            "/sensors/simulate",
            data={"asset_id": aid, "mode": "turbo", "count": "5"},
            follow_redirects=True,
        )
        assert b"Invalid simulation mode" in rv.data

    def test_simulator_engine_chiller_normal_ranges(self, app):
        """Unit-test the simulator engine directly for value ranges."""
        from app.sensors.simulator import generate_readings, _PROFILES
        with app.app_context():
            asset = Asset.query.filter_by(asset_code="CH-001").first()
            readings = generate_readings(asset, Condition.NORMAL, 20)
        assert len(readings) == 20
        profile = _PROFILES["Chiller"]
        for r in readings:
            lo, hi = profile["temperature"][0]
            assert lo <= r["temperature"] <= hi
            lo, hi = profile["vibration"][0]
            assert lo <= r["vibration"] <= hi

    def test_simulator_engine_critical_ranges(self, app):
        from app.sensors.simulator import generate_readings, _PROFILES
        with app.app_context():
            asset = Asset.query.filter_by(asset_code="CH-001").first()
            readings = generate_readings(asset, Condition.CRITICAL, 10)
        profile = _PROFILES["Chiller"]
        for r in readings:
            lo, hi = profile["temperature"][2]
            assert lo <= r["temperature"] <= hi


# ── 16. Validation edge-cases ─────────────────────────────────────────────────

class TestSensorValidation:
    def test_missing_asset_id_rejected(self, admin_client):
        rv = admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"temperature": 22.0, "timestamp": _now_iso()}),
            content_type="application/json",
        )
        assert rv.status_code == 400
        assert "asset_id" in rv.get_json().get("errors", [{}])[0].get("error", "")

    def test_unknown_asset_id_rejected(self, admin_client):
        rv = admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": 99999, "temperature": 22.0,
                             "timestamp": _now_iso()}),
            content_type="application/json",
        )
        assert rv.status_code == 400

    def test_non_numeric_temperature_rejected(self, admin_client, app):
        aid = _asset_id(app)
        rv = admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": aid, "temperature": "hot",
                             "timestamp": _now_iso()}),
            content_type="application/json",
        )
        assert rv.status_code == 400

    def test_all_sensor_values_missing_rejected(self, admin_client, app):
        aid = _asset_id(app)
        rv = admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": aid, "timestamp": _now_iso()}),
            content_type="application/json",
        )
        assert rv.status_code == 400
        err_text = json.dumps(rv.get_json())
        assert "sensor value" in err_text.lower() or "must be provided" in err_text.lower()

    def test_delayed_timestamp_rejected(self, admin_client, app):
        aid = _asset_id(app)
        old_ts = (datetime.now(timezone.utc) - timedelta(hours=25)).strftime(
            "%Y-%m-%dT%H:%M:%S+00:00"
        )
        rv = admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": aid, "temperature": 22.0, "timestamp": old_ts}),
            content_type="application/json",
        )
        assert rv.status_code == 400
        err_text = json.dumps(rv.get_json())
        assert "old" in err_text.lower() or "delay" in err_text.lower()

    def test_negative_operating_hours_rejected(self, admin_client, app):
        aid = _asset_id(app)
        rv = admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": aid, "operating_hours": -1}),
            content_type="application/json",
        )
        assert rv.status_code == 400
        assert "non-negative" in rv.get_json()["errors"][0]["error"]

    def test_invalid_timestamp_format_rejected(self, admin_client, app):
        aid = _asset_id(app)
        rv = admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": aid, "temperature": 22.0,
                             "timestamp": "not-a-date"}),
            content_type="application/json",
        )
        assert rv.status_code == 400

    def test_missing_timestamp_uses_now(self, admin_client, app):
        """Omitting timestamp should succeed and default to current time."""
        aid = _asset_id(app)
        rv = admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": aid, "temperature": 22.0}),
            content_type="application/json",
        )
        assert rv.status_code == 201
        with app.app_context():
            r = SensorReading.query.filter_by(asset_id=aid).first()
            assert r is not None
            assert r.timestamp is not None

    def test_manual_entry_no_values_rejected(self, admin_client, app):
        aid = _asset_id(app)
        rv = admin_client.post(
            "/sensors/new",
            data={"asset_id": aid, "temperature": "", "vibration": "",
                  "pressure": "", "current": "", "power_consumption": "",
                  "operating_hours": ""},
            follow_redirects=True,
        )
        assert b"sensor value" in rv.data.lower() or b"must be provided" in rv.data.lower()

    def test_manual_entry_invalid_number_rejected(self, admin_client, app):
        aid = _asset_id(app)
        rv = admin_client.post(
            "/sensors/new",
            data={"asset_id": aid, "temperature": "abc", "vibration": "",
                  "pressure": "", "current": "", "power_consumption": "",
                  "operating_hours": ""},
            follow_redirects=True,
        )
        assert b"Invalid value" in rv.data or b"invalid" in rv.data.lower()

    def test_manual_entry_saves_all_sensor_fields(self, admin_client, app):
        aid = _asset_id(app)
        values = {
            "temperature": "22.5",
            "vibration": "0.8",
            "pressure": "450",
            "current": "35",
            "power_consumption": "18.5",
            "operating_hours": "1200",
        }
        rv = admin_client.post(
            "/sensors/new",
            data={"asset_id": str(aid), **values},
            follow_redirects=True,
        )
        assert rv.status_code == 200
        with app.app_context():
            reading = SensorReading.query.filter_by(asset_id=aid).one()
            for field, value in values.items():
                assert getattr(reading, field) == float(value)
            assert reading.data_source == DataSource.MANUAL


# ── 17. Sensor index page ─────────────────────────────────────────────────────

class TestSensorIndex:
    def test_index_loads(self, admin_client):
        rv = admin_client.get("/sensors/")
        assert rv.status_code == 200
        assert b"Sensor Readings" in rv.data

    def test_index_shows_reading_after_ingest(self, admin_client, app):
        aid = _asset_id(app)
        admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": aid, "temperature": 55.5,
                             "timestamp": _now_iso()}),
            content_type="application/json",
        )
        rv = admin_client.get("/sensors/")
        assert b"55.5" in rv.data

    def test_index_filter_by_condition(self, admin_client, app):
        aid = _asset_id(app)
        # Insert one critical reading
        admin_client.post(
            "/sensors/api/ingest",
            data=json.dumps({"asset_id": aid, "temperature": 110.0,
                             "timestamp": _now_iso()}),
            content_type="application/json",
        )
        rv = admin_client.get("/sensors/?condition=critical")
        assert rv.status_code == 200
        assert b"Critical" in rv.data

    def test_index_filter_by_source(self, admin_client, app):
        aid = _asset_id(app)
        admin_client.post(
            "/sensors/simulate",
            data={"asset_id": aid, "mode": "normal", "count": "2"},
            follow_redirects=True,
        )
        rv = admin_client.get("/sensors/?source=simulator")
        assert rv.status_code == 200
        assert b"simulator" in rv.data.lower()
