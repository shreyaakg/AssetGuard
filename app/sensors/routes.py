import io
import csv
import math
from datetime import datetime, timezone, timedelta

from flask import (
    Blueprint, g, render_template, redirect, url_for, flash,
    request, Response,
)
from flask_login import current_user, login_required

from app import csrf, db
from app.api.auth import api_role_required, api_payload
from app.api.responses import api_error, api_success
from app.models.sensor import SensorReading, DataSource, Condition
from app.models.asset import Asset, AssetType
from app.models.user import Role
from app.predictions.automation import process_sensor_reading
from app.sensors.simulator import generate_readings
from app.sensors.validation import sensor_ranges
from app.auth.permissions import assigned_asset_ids

sensors_bp = Blueprint("sensors", __name__)

CSV_FIELDS = ["asset_id", "timestamp", "temperature", "vibration",
              "pressure", "current", "power_consumption", "operating_hours"]

# Maximum age of a reading timestamp before it is flagged as delayed (hours)
MAX_DELAY_HOURS = 24


def _process_saved_readings(readings: list[SensorReading]) -> dict:
    summary = {
        "predictions_created": 0,
        "alerts_created": 0,
        "work_orders_created": 0,
        "warnings": [],
    }
    actor_id = getattr(g, "api_user_id", None)
    if actor_id is None and current_user.is_authenticated:
        actor_id = current_user.id
    if actor_id is None:
        raise RuntimeError("Sensor ingestion requires an authenticated user.")
    for reading in readings:
        outcome = process_sensor_reading(reading, actor_id)
        summary["alerts_created"] += int(outcome["alert_created"])
        summary["work_orders_created"] += int(outcome["work_order_created"])
        if outcome["warning"]:
            summary["warnings"].append(outcome["warning"])
        elif outcome["prediction"] is not None:
            summary["predictions_created"] += 1
    return summary


# ── helpers ──────────────────────────────────────────────────────────────────

def _parse_float(value):
    """Return float or None; raise ValueError on non-numeric non-empty input."""
    if value is None:
        return None
    s = str(value).strip()
    if s == "":
        return None
    parsed = float(s)
    if not math.isfinite(parsed):
        raise ValueError("value must be finite")
    return parsed


def _determine_condition(reading: SensorReading, asset: Asset) -> str:
    """Derive condition from sensor values using simple thresholds."""
    critical_flags = []
    warning_flags = []

    if reading.temperature is not None:
        if reading.temperature > 100:
            critical_flags.append(True)
        elif reading.temperature > 70:
            warning_flags.append(True)

    if reading.vibration is not None:
        if reading.vibration > 4.0:
            critical_flags.append(True)
        elif reading.vibration > 2.0:
            warning_flags.append(True)

    if reading.pressure is not None:
        if reading.pressure > 800:
            critical_flags.append(True)
        elif reading.pressure > 600:
            warning_flags.append(True)

    if reading.current is not None:
        if reading.current > 200:
            critical_flags.append(True)
        elif reading.current > 100:
            warning_flags.append(True)

    if critical_flags:
        return Condition.CRITICAL
    if warning_flags:
        return Condition.WARNING
    return Condition.NORMAL


def _validate_record(rec: object, source: str) -> tuple[dict | None, str | None]:
    """
    Validate a raw record dict.
    Returns (cleaned_dict, None) on success or (None, error_message) on failure.
    """
    if not isinstance(rec, dict):
        return None, "Each reading must be a JSON object"

    asset_id = rec.get("asset_id")
    if not asset_id:
        return None, "asset_id is required"
    try:
        asset_id = int(asset_id)
    except (ValueError, TypeError):
        return None, f"asset_id must be an integer, got: {asset_id!r}"

    if current_user.is_authenticated and current_user.role == Role.TECHNICIAN:
        if asset_id not in assigned_asset_ids(current_user.id):
            return None, f"No accessible asset found with id={asset_id}"
    asset = db.session.get(Asset, asset_id)
    if asset is None:
        return None, f"No asset found with id={asset_id}"
    if asset.asset_type not in AssetType.ALL:
        return None, f"Unsupported asset type for asset_id={asset_id}"

    # Parse numeric fields — reject non-numeric non-empty values
    numeric_fields = ["temperature", "vibration", "pressure", "current",
                      "power_consumption", "operating_hours"]
    cleaned = {"asset_id": asset_id}
    ranges = sensor_ranges(asset.asset_type)
    for field in numeric_fields:
        try:
            cleaned[field] = _parse_float(rec.get(field))
        except (ValueError, OverflowError):
            return None, f"Invalid value for {field}: {rec.get(field)!r}"
        if field == "operating_hours" and cleaned[field] is not None and cleaned[field] < 0:
            return None, "Invalid value for operating_hours: must be non-negative"
        value = cleaned[field]
        if value is not None:
            minimum, maximum = ranges[field]
            if not minimum <= value <= maximum:
                return None, (
                    f"Invalid value for {field} on {asset.asset_type}: "
                    f"must be between {minimum:g} and {maximum:g}"
                )

    # At least one sensor value must be present
    if all(cleaned.get(f) is None for f in numeric_fields):
        return None, "At least one sensor value must be provided"

    # Timestamp
    ts_raw = rec.get("timestamp")
    if ts_raw and str(ts_raw).strip():
        try:
            if isinstance(ts_raw, datetime):
                ts = ts_raw
            else:
                ts = datetime.fromisoformat(str(ts_raw).strip())
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            # Delayed timestamp check
            age = datetime.now(timezone.utc) - ts
            if age > timedelta(hours=MAX_DELAY_HOURS):
                return None, (
                    f"Timestamp {ts.isoformat()} is more than {MAX_DELAY_HOURS}h old"
                )
        except ValueError:
            return None, f"Invalid timestamp format: {ts_raw!r}"
    else:
        ts = datetime.now(timezone.utc)

    cleaned["timestamp"] = ts
    cleaned["data_source"] = source
    return cleaned, None


# ── index ─────────────────────────────────────────────────────────────────────

@sensors_bp.route("/")
@login_required
def index():
    page = request.args.get("page", 1, type=int)
    asset_id = request.args.get("asset_id", type=int)
    condition = request.args.get("condition", "")
    source = request.args.get("source", "")

    q = SensorReading.query
    if current_user.role == Role.TECHNICIAN:
        q = q.filter(SensorReading.asset_id.in_(assigned_asset_ids(current_user.id)))
    if asset_id:
        q = q.filter_by(asset_id=asset_id)
    if condition:
        q = q.filter_by(condition=condition)
    if source:
        q = q.filter_by(data_source=source)

    readings = q.order_by(SensorReading.timestamp.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    assets = Asset.query.order_by(Asset.asset_name).all()
    if current_user.role == Role.TECHNICIAN:
        assets = [asset for asset in assets if asset.id in assigned_asset_ids(current_user.id)]
    return render_template(
        "sensors/index.html",
        readings=readings,
        assets=assets,
        asset_id=asset_id,
        condition=condition,
        source=source,
        Condition=Condition,
        DataSource=DataSource,
    )


# ── manual entry ──────────────────────────────────────────────────────────────

@sensors_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    assets = Asset.query.order_by(Asset.asset_name).all()
    if current_user.role == Role.TECHNICIAN:
        assets = [asset for asset in assets if asset.id in assigned_asset_ids(current_user.id)]
    if request.method == "POST":
        rec = {f: request.form.get(f, "").strip() for f in CSV_FIELDS}
        cleaned, err = _validate_record(rec, DataSource.MANUAL)
        if err:
            flash(err, "danger")
            return render_template("sensors/form.html", assets=assets)

        r = SensorReading(**cleaned)
        r.condition = _determine_condition(r, db.session.get(Asset, cleaned["asset_id"]))
        db.session.add(r)
        db.session.commit()
        automation = _process_saved_readings([r])
        if automation["warnings"]:
            flash(
                f"Sensor reading recorded, but automated prediction was skipped: "
                f"{automation['warnings'][0]}",
                "warning",
            )
        else:
            flash("Sensor reading recorded and automated prediction completed.", "success")
        return redirect(url_for("sensors.index"))
    return render_template("sensors/form.html", assets=assets)


# ── CSV upload ────────────────────────────────────────────────────────────────

@sensors_bp.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    if request.method == "POST":
        f = request.files.get("csv_file")
        if not f or not f.filename:
            flash("No file selected.", "danger")
            return render_template("sensors/upload.html", max_delay_hours=MAX_DELAY_HOURS)

        try:
            content = f.stream.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            flash("CSV file must use UTF-8 encoding.", "danger")
            return render_template("sensors/upload.html", max_delay_hours=MAX_DELAY_HOURS)

        stream = io.StringIO(content)
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            flash("CSV file is empty or missing a header row.", "danger")
            return render_template("sensors/upload.html", max_delay_hours=MAX_DELAY_HOURS)

        reader.fieldnames = [name.strip() if name else "" for name in reader.fieldnames]
        if "asset_id" not in reader.fieldnames:
            flash("CSV must include an asset_id column.", "danger")
            return render_template("sensors/upload.html", max_delay_hours=MAX_DELAY_HOURS)

        created_readings, errors = [], []
        for i, row in enumerate(reader, start=2):  # row 1 = header
            cleaned, err = _validate_record(row, DataSource.CSV)
            if err:
                errors.append(f"Row {i}: {err}")
                continue
            r = SensorReading(**cleaned)
            r.condition = _determine_condition(r, db.session.get(Asset, cleaned["asset_id"]))
            db.session.add(r)
            created_readings.append(r)

        if created_readings:
            db.session.commit()
        automation = _process_saved_readings(created_readings)
        if errors:
            for e in errors[:10]:
                flash(e, "warning")
        for warning in automation["warnings"][:10]:
            flash(f"Reading saved; automated prediction skipped: {warning}", "warning")
        flash(
            f"{len(created_readings)} reading(s) imported; "
            f"{automation['predictions_created']} prediction(s) generated.",
            "success" if created_readings else "info",
        )
        return redirect(url_for("sensors.index"))

    return render_template("sensors/upload.html", max_delay_hours=MAX_DELAY_HOURS)


# ── sample CSV download ───────────────────────────────────────────────────────

@sensors_bp.route("/sample-csv")
@login_required
def sample_csv():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(CSV_FIELDS)
    # Use the first available asset; leave the id blank if setup is incomplete.
    asset_query = Asset.query.order_by(Asset.id)
    if current_user.role == Role.TECHNICIAN:
        asset_query = asset_query.filter(
            Asset.id.in_(assigned_asset_ids(current_user.id))
        )
    asset = asset_query.first()
    aid = asset.id if asset else ""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    writer.writerows([
        [aid, timestamp, "22.5", "0.8", "450", "35.0", "18.5", "1200"],
        [aid, timestamp, "110.0", "5.0", "850", "220.0", "250.0", "1200"],
    ])
    output.seek(0)
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=sample_sensor_readings.csv"},
    )


# ── simulator ─────────────────────────────────────────────────────────────────

@sensors_bp.route("/simulate", methods=["GET", "POST"])
@login_required
def simulate():
    assets = Asset.query.order_by(Asset.asset_name).all()
    if current_user.role == Role.TECHNICIAN:
        assets = [asset for asset in assets if asset.id in assigned_asset_ids(current_user.id)]
    if request.method == "POST":
        asset_id = request.form.get("asset_id", type=int)
        mode = request.form.get("mode", Condition.NORMAL)
        try:
            count = int(request.form.get("count", 10))
            if not (1 <= count <= 200):
                raise ValueError
        except ValueError:
            flash("Number of readings must be between 1 and 200.", "danger")
            return render_template("sensors/simulate.html", assets=assets, Condition=Condition)

        if not asset_id:
            flash("Please select an asset.", "danger")
            return render_template("sensors/simulate.html", assets=assets, Condition=Condition)

        asset = db.session.get(Asset, asset_id)
        if asset is None:
            flash("Unknown asset.", "danger")
            return render_template("sensors/simulate.html", assets=assets, Condition=Condition)
        if current_user.role == Role.TECHNICIAN and asset.id not in assigned_asset_ids(current_user.id):
            flash("Technicians may simulate readings only for assigned assets.", "danger")
            return render_template("sensors/simulate.html", assets=assets, Condition=Condition)

        if mode not in Condition.ALL:
            flash("Invalid simulation mode.", "danger")
            return render_template("sensors/simulate.html", assets=assets, Condition=Condition)

        recs = generate_readings(asset, mode, count)
        readings = []
        for rec in recs:
            cleaned, err = _validate_record(rec, DataSource.SIMULATOR)
            if err:
                flash(f"Simulator output failed validation: {err}", "danger")
                return render_template("sensors/simulate.html", assets=assets, Condition=Condition), 400
            cleaned["condition"] = mode
            r = SensorReading(**cleaned)
            db.session.add(r)
            readings.append(r)
        db.session.commit()
        automation = _process_saved_readings(readings)
        if automation["warnings"]:
            flash(
                f"{count} simulated reading(s) saved; "
                f"{automation['predictions_created']} prediction(s) generated. "
                f"First warning: {automation['warnings'][0]}",
                "warning",
            )
        else:
            flash(
                f"{count} simulated reading(s) generated for {asset.asset_name} "
                f"[{mode}]; {automation['predictions_created']} prediction(s) generated.",
                "success",
            )
        return redirect(url_for("sensors.index", asset_id=asset_id))

    return render_template("sensors/simulate.html", assets=assets, Condition=Condition)


# ── JSON API ingestion ────────────────────────────────────────────────────────

@sensors_bp.route("/api/ingest", methods=["POST"])
@csrf.exempt
@api_role_required(Role.ADMIN, Role.MAINTENANCE_MANAGER)
def ingest():
    """Authenticated JSON endpoint for bulk sensor ingestion."""
    data, error_response = api_payload()
    if error_response:
        return error_response
    records = data if isinstance(data, list) else [data]

    created_readings, errors = [], []

    for i, rec in enumerate(records):
        cleaned, err = _validate_record(rec, DataSource.API)
        if err:
            errors.append({"index": i, "error": err})
            continue
        r = SensorReading(**cleaned)
        r.condition = _determine_condition(r, db.session.get(Asset, cleaned["asset_id"]))
        db.session.add(r)
        created_readings.append(r)

    if created_readings:
        db.session.commit()
    automation = _process_saved_readings(created_readings)

    response = {
        "created": len(created_readings),
        "predictions_created": automation["predictions_created"],
    }
    if errors:
        response["errors"] = errors
    if automation["warnings"]:
        response["automation_warnings"] = automation["warnings"]
    if not created_readings:
        return api_error(
            "No sensor readings were accepted.",
            400,
            "validation_error",
            data=response,
            **response,
        )
    return api_success(response, 201, **response)
