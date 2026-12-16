from flask import Blueprint, abort, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from app import db
from app.models.asset import Asset, AssetType, AssetStatus
from app.models.building import Building
from app.models.user import Role
from app.auth.permissions import assigned_asset_ids

assets_bp = Blueprint("assets", __name__)


def _installation_date(value, default=None):
    if not value:
        return default
    from datetime import date

    try:
        return date.fromisoformat(value)
    except ValueError:
        abort(400, description="Enter a valid installation date.")


def _require_manager():
    if not current_user.has_role(Role.ADMIN, Role.MAINTENANCE_MANAGER):
        flash("Access denied.", "danger")
        return redirect(url_for("main.dashboard"))


@assets_bp.route("/")
@login_required
def index():
    page = request.args.get("page", 1, type=int)
    status_filter = request.args.get("status", "")
    building_filter = request.args.get("building_id", "", type=str)
    q = Asset.query
    if current_user.role == Role.TECHNICIAN:
        q = q.filter(Asset.id.in_(assigned_asset_ids(current_user.id)))
    if status_filter:
        q = q.filter_by(operating_status=status_filter)
    if building_filter:
        q = q.filter_by(building_id=int(building_filter))
    # Technicians see all assets (view-only enforced in template)
    assets = q.order_by(Asset.asset_name).paginate(page=page, per_page=20, error_out=False)
    buildings = Building.query.order_by(Building.building_name).all()
    return render_template(
        "assets/index.html",
        assets=assets,
        status_filter=status_filter,
        building_filter=building_filter,
        statuses=AssetStatus.ALL,
        buildings=buildings,
    )


@assets_bp.route("/<int:asset_id>")
@login_required
def detail(asset_id):
    asset = Asset.query.get_or_404(asset_id)
    if current_user.role == Role.TECHNICIAN and asset.id not in assigned_asset_ids(current_user.id):
        abort(404)
    readings = asset.sensor_readings.order_by(None).order_by(
        db.text("timestamp desc")).limit(10).all()
    alerts = asset.alerts.order_by(None).order_by(db.text("created_at desc")).limit(5).all()
    work_orders = asset.work_orders.order_by(None).order_by(db.text("created_at desc")).limit(5).all()
    predictions = asset.predictions.order_by(None).order_by(db.text("predicted_at desc")).limit(5).all()
    return render_template("assets/detail.html", asset=asset, readings=readings,
                           alerts=alerts, work_orders=work_orders, predictions=predictions)


@assets_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    redir = _require_manager()
    if redir:
        return redir
    buildings = Building.query.order_by(Building.building_name).all()
    if request.method == "POST":
        code = request.form.get("asset_code", "").strip()
        name = request.form.get("asset_name", "").strip()
        if not code or not name:
            flash("Asset code and name are required.", "danger")
            return render_template("assets/form.html", asset=None, buildings=buildings,
                                   types=AssetType.ALL, statuses=AssetStatus.ALL)
        if len(code) > 64 or len(name) > 128:
            abort(400, description="Asset code or name exceeds the allowed length.")
        if Asset.query.filter_by(asset_code=code).first():
            flash("Asset code already exists.", "danger")
            return render_template("assets/form.html", asset=None, buildings=buildings,
                                   types=AssetType.ALL, statuses=AssetStatus.ALL)
        asset_type = request.form.get("asset_type", AssetType.CHILLER)
        status = request.form.get("operating_status", AssetStatus.HEALTHY)
        building_raw = request.form.get("building_id", "").strip()
        try:
            building_id = int(building_raw) if building_raw else None
        except ValueError:
            abort(400, description="Select a valid building.")
        if asset_type not in AssetType.ALL or status not in AssetStatus.ALL:
            abort(400, description="Select a supported asset type and status.")
        if building_id is not None and db.session.get(Building, building_id) is None:
            abort(400, description="Select a valid building.")
        inst_raw = request.form.get("installation_date", "")
        inst_date = _installation_date(inst_raw)
        a = Asset(
            asset_code=code,
            asset_name=name,
            asset_type=asset_type,
            asset_location=request.form.get("asset_location", "").strip(),
            manufacturer=request.form.get("manufacturer", "").strip(),
            model_number=request.form.get("model_number", "").strip(),
            installation_date=inst_date,
            operating_status=status,
            building_id=building_id,
        )
        db.session.add(a)
        db.session.commit()
        flash("Asset created.", "success")
        return redirect(url_for("assets.detail", asset_id=a.id))
    return render_template("assets/form.html", asset=None, buildings=buildings,
                           types=AssetType.ALL, statuses=AssetStatus.ALL)


@assets_bp.route("/<int:asset_id>/edit", methods=["GET", "POST"])
@login_required
def edit(asset_id):
    redir = _require_manager()
    if redir:
        return redir
    asset = Asset.query.get_or_404(asset_id)
    buildings = Building.query.order_by(Building.building_name).all()
    if request.method == "POST":
        inst_raw = request.form.get("installation_date", "")
        inst_date = _installation_date(inst_raw, asset.installation_date)
        asset_type = request.form.get("asset_type", asset.asset_type)
        status = request.form.get("operating_status", asset.operating_status)
        building_raw = request.form.get("building_id", "").strip()
        try:
            building_id = int(building_raw) if building_raw else None
        except ValueError:
            abort(400, description="Select a valid building.")
        if asset_type not in AssetType.ALL or status not in AssetStatus.ALL:
            abort(400, description="Select a supported asset type and status.")
        if building_id is not None and db.session.get(Building, building_id) is None:
            abort(400, description="Select a valid building.")
        name = request.form.get("asset_name", asset.asset_name).strip()
        if not name or len(name) > 128:
            abort(400, description="Enter an asset name of 1 to 128 characters.")
        asset.asset_name = name
        asset.asset_type = asset_type
        asset.asset_location = request.form.get("asset_location", "").strip()
        asset.manufacturer = request.form.get("manufacturer", "").strip()
        asset.model_number = request.form.get("model_number", "").strip()
        asset.installation_date = inst_date
        asset.operating_status = status
        asset.building_id = building_id
        db.session.commit()
        flash("Asset updated.", "success")
        return redirect(url_for("assets.detail", asset_id=asset.id))
    return render_template("assets/form.html", asset=asset, buildings=buildings,
                           types=AssetType.ALL, statuses=AssetStatus.ALL)


@assets_bp.route("/<int:asset_id>/delete", methods=["POST"])
@login_required
def delete(asset_id):
    redir = _require_manager()
    if redir:
        return redir
    asset = Asset.query.get_or_404(asset_id)
    # Safe delete: check for related records
    if asset.work_orders.count() > 0:
        flash("Cannot delete asset with associated work orders.", "danger")
        return redirect(url_for("assets.detail", asset_id=asset.id))
    if asset.alerts.count() > 0:
        flash("Cannot delete asset with associated alerts.", "danger")
        return redirect(url_for("assets.detail", asset_id=asset.id))
    db.session.delete(asset)
    db.session.commit()
    flash("Asset deleted.", "info")
    return redirect(url_for("assets.index"))
