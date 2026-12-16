from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from app import db
from app.models.building import Building
from app.models.user import Role
from app.auth.permissions import assigned_asset_ids

buildings_bp = Blueprint("buildings", __name__)


def _require_manager():
    if not current_user.has_role(Role.ADMIN, Role.MAINTENANCE_MANAGER):
        flash("Access denied.", "danger")
        return redirect(url_for("main.dashboard"))


@buildings_bp.route("/")
@login_required
def index():
    buildings = Building.query.order_by(Building.building_name).all()
    return render_template("buildings/index.html", buildings=buildings)


@buildings_bp.route("/<int:building_id>")
@login_required
def detail(building_id):
    building = Building.query.get_or_404(building_id)
    assets = building.assets.all()
    if current_user.role == Role.TECHNICIAN:
        allowed_ids = assigned_asset_ids(current_user.id)
        assets = [asset for asset in assets if asset.id in allowed_ids]
    return render_template("buildings/detail.html", building=building, assets=assets)


@buildings_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    redir = _require_manager()
    if redir:
        return redir
    if request.method == "POST":
        name = request.form.get("building_name", "").strip()
        code = request.form.get("building_code", "").strip().upper()
        if not name:
            flash("Building name is required.", "danger")
            return render_template("buildings/form.html", building=None)
        if not code:
            flash("Building code is required.", "danger")
            return render_template("buildings/form.html", building=None)
        if Building.query.filter_by(building_code=code).first():
            flash("Building code already exists.", "danger")
            return render_template("buildings/form.html", building=None)
        b = Building(
            building_name=name,
            building_code=code,
            location=request.form.get("location", "").strip(),
            description=request.form.get("description", "").strip(),
        )
        db.session.add(b)
        db.session.commit()
        flash("Building created.", "success")
        return redirect(url_for("buildings.index"))
    return render_template("buildings/form.html", building=None)


@buildings_bp.route("/<int:building_id>/edit", methods=["GET", "POST"])
@login_required
def edit(building_id):
    redir = _require_manager()
    if redir:
        return redir
    building = Building.query.get_or_404(building_id)
    if request.method == "POST":
        name = request.form.get("building_name", "").strip()
        code = request.form.get("building_code", "").strip().upper()
        if not name:
            flash("Building name is required.", "danger")
            return render_template("buildings/form.html", building=building)
        if not code:
            flash("Building code is required.", "danger")
            return render_template("buildings/form.html", building=building)
        existing = Building.query.filter_by(building_code=code).first()
        if existing and existing.id != building.id:
            flash("Building code already in use.", "danger")
            return render_template("buildings/form.html", building=building)
        building.building_name = name
        building.building_code = code
        building.location = request.form.get("location", "").strip()
        building.description = request.form.get("description", "").strip()
        db.session.commit()
        flash("Building updated.", "success")
        return redirect(url_for("buildings.detail", building_id=building.id))
    return render_template("buildings/form.html", building=building)


@buildings_bp.route("/<int:building_id>/delete", methods=["POST"])
@login_required
def delete(building_id):
    redir = _require_manager()
    if redir:
        return redir
    building = Building.query.get_or_404(building_id)
    if building.assets.count() > 0:
        flash("Cannot delete building with associated assets. Remove or reassign assets first.", "danger")
        return redirect(url_for("buildings.detail", building_id=building.id))
    db.session.delete(building)
    db.session.commit()
    flash("Building deleted.", "info")
    return redirect(url_for("buildings.index"))
