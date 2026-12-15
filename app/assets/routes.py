from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from app import db
from app.models.asset import Asset, AssetType, AssetStatus
from app.models.building import Building
from app.models.user import Role

assets_bp = Blueprint("assets", __name__)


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
        if Asset.query.filter_by(asset_code=code).first():
            flash("Asset code already exists.", "danger")
            return render_template("assets/form.html", asset=None, buildings=buildings,
                                   types=AssetType.ALL, statuses=AssetStatus.ALL)
        from datetime import date
        inst_raw = request.form.get("installation_date", "")
        inst_date = None
        if inst_raw:
            try:
                inst_date = date.fromisoformat(inst_raw)
            except ValueError:
                pass
        a = Asset(
            asset_code=code,
            asset_name=name,
            asset_type=request.form.get("asset_type", AssetType.CHILLER),
            asset_location=request.form.get("asset_location", "").strip(),
            manufacturer=request.form.get("manufacturer", "").strip(),
            model_number=request.form.get("model_number", "").strip(),
            installation_date=inst_date,
            operating_status=request.form.get("operating_status", AssetStatus.HEALTHY),
            building_id=request.form.get("building_id") or None,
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
        from datetime import date
        inst_raw = request.form.get("installation_date", "")
        inst_date = asset.installation_date
        if inst_raw:
            try:
                inst_date = date.fromisoformat(inst_raw)
            except ValueError:
                pass
        asset.asset_name = request.form.get("asset_name", asset.asset_name).strip()
        asset.asset_type = request.form.get("asset_type", asset.asset_type)
        asset.asset_location = request.form.get("asset_location", "").strip()
        asset.manufacturer = request.form.get("manufacturer", "").strip()
        asset.model_number = request.form.get("model_number", "").strip()
        asset.installation_date = inst_date
        asset.operating_status = request.form.get("operating_status", asset.operating_status)
        asset.building_id = request.form.get("building_id") or None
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
