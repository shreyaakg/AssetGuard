from datetime import datetime, timezone
from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required
from app import db
from app.models.sensor import SensorReading
from app.models.asset import Asset

sensors_bp = Blueprint("sensors", __name__)


@sensors_bp.route("/")
@login_required
def index():
    page = request.args.get("page", 1, type=int)
    asset_id = request.args.get("asset_id", type=int)
    q = SensorReading.query
    if asset_id:
        q = q.filter_by(asset_id=asset_id)
    readings = q.order_by(SensorReading.timestamp.desc()).paginate(page=page, per_page=20, error_out=False)
    assets = Asset.query.order_by(Asset.asset_name).all()
    return render_template("sensors/index.html", readings=readings, assets=assets, asset_id=asset_id)


@sensors_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    assets = Asset.query.order_by(Asset.asset_name).all()
    if request.method == "POST":
        asset_id = request.form.get("asset_id", type=int)
        if not asset_id:
            flash("Asset is required.", "danger")
            return render_template("sensors/form.html", assets=assets)
        def _float(key):
            v = request.form.get(key, "").strip()
            return float(v) if v else None
        r = SensorReading(
            asset_id=asset_id,
            temperature=_float("temperature"),
            vibration=_float("vibration"),
            pressure=_float("pressure"),
            current=_float("current"),
            timestamp=datetime.now(timezone.utc),
        )
        db.session.add(r)
        db.session.commit()
        flash("Sensor reading recorded.", "success")
        return redirect(url_for("sensors.index"))
    return render_template("sensors/form.html", assets=assets)


@sensors_bp.route("/api/ingest", methods=["POST"])
def ingest():
    """JSON endpoint for bulk sensor ingestion."""
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "No JSON body"}), 400
    records = data if isinstance(data, list) else [data]
    created = 0
    for rec in records:
        asset_id = rec.get("asset_id")
        if not asset_id:
            continue
        r = SensorReading(
            asset_id=asset_id,
            temperature=rec.get("temperature"),
            vibration=rec.get("vibration"),
            pressure=rec.get("pressure"),
            current=rec.get("current"),
        )
        db.session.add(r)
        created += 1
    db.session.commit()
    return jsonify({"created": created}), 201
