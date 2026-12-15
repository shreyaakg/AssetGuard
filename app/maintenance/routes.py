from datetime import date
from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from app import db
from app.models.maintenance import MaintenanceSchedule, MaintenanceFrequency
from app.models.asset import Asset
from app.models.user import Role

maintenance_bp = Blueprint("maintenance", __name__)


def _require_manager():
    if not current_user.has_role(Role.ADMIN, Role.MAINTENANCE_MANAGER):
        flash("Access denied.", "danger")
        return redirect(url_for("main.dashboard"))


@maintenance_bp.route("/")
@login_required
def index():
    page = request.args.get("page", 1, type=int)
    asset_id = request.args.get("asset_id", type=int)
    q = MaintenanceSchedule.query.filter_by(is_active=True)
    if asset_id:
        q = q.filter_by(asset_id=asset_id)
    schedules = q.order_by(MaintenanceSchedule.next_due.asc()).paginate(
        page=page, per_page=20, error_out=False
    )
    assets = Asset.query.order_by(Asset.asset_name).all()
    today = date.today()
    return render_template(
        "maintenance/index.html",
        schedules=schedules,
        assets=assets,
        asset_id=asset_id,
        today=today,
    )


@maintenance_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    redir = _require_manager()
    if redir:
        return redir
    assets = Asset.query.order_by(Asset.asset_name).all()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        asset_id = request.form.get("asset_id", type=int)
        next_due_raw = request.form.get("next_due", "")
        if not title or not asset_id or not next_due_raw:
            flash("Title, asset, and next due date are required.", "danger")
            return render_template("maintenance/form.html", schedule=None, assets=assets,
                                   frequencies=MaintenanceFrequency.ALL)
        try:
            next_due = date.fromisoformat(next_due_raw)
        except ValueError:
            flash("Invalid date format.", "danger")
            return render_template("maintenance/form.html", schedule=None, assets=assets,
                                   frequencies=MaintenanceFrequency.ALL)
        s = MaintenanceSchedule(
            title=title,
            description=request.form.get("description", "").strip(),
            frequency=request.form.get("frequency", MaintenanceFrequency.MONTHLY),
            next_due=next_due,
            asset_id=asset_id,
            created_by_id=current_user.id,
        )
        db.session.add(s)
        db.session.commit()
        flash("Maintenance schedule created.", "success")
        return redirect(url_for("maintenance.index"))
    return render_template("maintenance/form.html", schedule=None, assets=assets,
                           frequencies=MaintenanceFrequency.ALL)


@maintenance_bp.route("/<int:schedule_id>/edit", methods=["GET", "POST"])
@login_required
def edit(schedule_id):
    redir = _require_manager()
    if redir:
        return redir
    s = MaintenanceSchedule.query.get_or_404(schedule_id)
    assets = Asset.query.order_by(Asset.asset_name).all()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        next_due_raw = request.form.get("next_due", "")
        last_raw = request.form.get("last_performed", "")
        if not title or not next_due_raw:
            flash("Title and next due date are required.", "danger")
            return render_template("maintenance/form.html", schedule=s, assets=assets,
                                   frequencies=MaintenanceFrequency.ALL)
        try:
            s.next_due = date.fromisoformat(next_due_raw)
        except ValueError:
            flash("Invalid next due date.", "danger")
            return render_template("maintenance/form.html", schedule=s, assets=assets,
                                   frequencies=MaintenanceFrequency.ALL)
        s.title = title
        s.description = request.form.get("description", "").strip()
        s.frequency = request.form.get("frequency", s.frequency)
        s.asset_id = request.form.get("asset_id", type=int) or s.asset_id
        s.is_active = request.form.get("is_active") == "on"
        if last_raw:
            try:
                s.last_performed = date.fromisoformat(last_raw)
            except ValueError:
                pass
        db.session.commit()
        flash("Schedule updated.", "success")
        return redirect(url_for("maintenance.index"))
    return render_template("maintenance/form.html", schedule=s, assets=assets,
                           frequencies=MaintenanceFrequency.ALL)


@maintenance_bp.route("/<int:schedule_id>/complete", methods=["POST"])
@login_required
def mark_complete(schedule_id):
    s = MaintenanceSchedule.query.get_or_404(schedule_id)
    from datetime import timedelta
    s.last_performed = date.today()
    intervals = {
        "daily": timedelta(days=1),
        "weekly": timedelta(weeks=1),
        "monthly": timedelta(days=30),
        "quarterly": timedelta(days=91),
        "annually": timedelta(days=365),
    }
    s.next_due = date.today() + intervals.get(s.frequency, timedelta(days=30))
    db.session.commit()
    flash("Maintenance marked as complete. Next due date updated.", "success")
    return redirect(url_for("maintenance.index"))


@maintenance_bp.route("/<int:schedule_id>/delete", methods=["POST"])
@login_required
def delete(schedule_id):
    redir = _require_manager()
    if redir:
        return redir
    s = MaintenanceSchedule.query.get_or_404(schedule_id)
    db.session.delete(s)
    db.session.commit()
    flash("Schedule deleted.", "info")
    return redirect(url_for("maintenance.index"))
