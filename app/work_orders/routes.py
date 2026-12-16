from datetime import datetime, timezone
import math
from flask import Blueprint, abort, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from flask_wtf.csrf import generate_csrf, validate_csrf
from wtforms.validators import ValidationError
from app import db
from app.models.work_order import WorkOrder, WorkOrderStatus, WorkOrderPriority
from app.models.asset import Asset
from app.models.user import User, Role

work_orders_bp = Blueprint("work_orders", __name__)

_VALID_PRIORITIES = {
    WorkOrderPriority.LOW,
    WorkOrderPriority.MEDIUM,
    WorkOrderPriority.HIGH,
    WorkOrderPriority.URGENT,
}
_VALID_STATUSES = {
    WorkOrderStatus.OPEN,
    WorkOrderStatus.IN_PROGRESS,
    WorkOrderStatus.ON_HOLD,
    WorkOrderStatus.COMPLETED,
    WorkOrderStatus.CANCELLED,
}


def _optional_hours(raw_value, label):
    if not raw_value or not raw_value.strip():
        return None
    try:
        hours = float(raw_value)
    except (TypeError, ValueError, OverflowError):
        abort(400, description=f"{label} must be a non-negative number.")
    if not math.isfinite(hours) or hours < 0:
        abort(400, description=f"{label} must be a non-negative number.")
    return hours


def _scheduled_date(raw_value):
    if not raw_value:
        return None
    try:
        return datetime.fromisoformat(raw_value)
    except ValueError:
        abort(400, description="Enter a valid scheduled date.")


def _assignee(raw_value):
    if not raw_value:
        return None
    try:
        user_id = int(raw_value)
    except (TypeError, ValueError):
        abort(400, description="Select an active Technician for assignment.")
    user = User.query.filter_by(
        id=user_id,
        role=Role.TECHNICIAN,
        is_active=True,
    ).first()
    if user is None:
        abort(400, description="Select an active Technician for assignment.")
    return user.id


@work_orders_bp.route("/")
@login_required
def index():
    page = request.args.get("page", 1, type=int)
    status_filter = request.args.get("status", "")
    q = WorkOrder.query
    if status_filter:
        q = q.filter_by(status=status_filter)
    if current_user.role == Role.TECHNICIAN:
        q = q.filter_by(assigned_to_id=current_user.id)
    work_orders = q.order_by(WorkOrder.created_at.desc()).paginate(page=page, per_page=20, error_out=False)
    return render_template("work_orders/index.html", work_orders=work_orders,
                           status_filter=status_filter, statuses=WorkOrderStatus.__dict__)


@work_orders_bp.route("/<int:wo_id>")
@login_required
def detail(wo_id):
    wo = WorkOrder.query.get_or_404(wo_id)
    if current_user.role == Role.TECHNICIAN and wo.assigned_to_id != current_user.id:
        abort(404)
    progress_csrf_token = None
    if current_user.role == Role.TECHNICIAN and wo.assigned_to_id == current_user.id:
        progress_csrf_token = generate_csrf()
    return render_template(
        "work_orders/detail.html",
        wo=wo,
        progress_csrf_token=progress_csrf_token,
    )


@work_orders_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    if not current_user.has_role(Role.ADMIN, Role.MAINTENANCE_MANAGER):
        flash("Access denied.", "danger")
        return redirect(url_for("main.dashboard"))
    assets = Asset.query.order_by(Asset.asset_name).all()
    technicians = User.query.filter_by(role=Role.TECHNICIAN, is_active=True).all()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        asset_id = request.form.get("asset_id", type=int)
        if not title or not asset_id:
            flash("Title and asset are required.", "danger")
            return render_template("work_orders/form.html", wo=None, assets=assets,
                                   technicians=technicians, priorities=WorkOrderPriority.__dict__,
                                   statuses=WorkOrderStatus.__dict__)
        if len(title) > 256 or db.session.get(Asset, asset_id) is None:
            abort(400, description="Enter a valid work order title and asset.")
        priority = request.form.get("priority", WorkOrderPriority.MEDIUM)
        if priority not in _VALID_PRIORITIES:
            abort(400, description="Select a valid work order priority.")
        sched_date = _scheduled_date(request.form.get("scheduled_date", ""))
        estimated_hours = _optional_hours(
            request.form.get("estimated_hours", ""),
            "Estimated hours",
        )
        wo = WorkOrder(
            title=title,
            description=request.form.get("description", "").strip(),
            asset_id=asset_id,
            priority=priority,
            status=WorkOrderStatus.OPEN,
            assigned_to_id=_assignee(request.form.get("assigned_to_id", "")),
            created_by_id=current_user.id,
            scheduled_date=sched_date,
            estimated_hours=estimated_hours,
        )
        db.session.add(wo)
        db.session.commit()
        flash("Work order created.", "success")
        return redirect(url_for("work_orders.detail", wo_id=wo.id))
    return render_template("work_orders/form.html", wo=None, assets=assets,
                           technicians=technicians, priorities=WorkOrderPriority.__dict__,
                           statuses=WorkOrderStatus.__dict__)


@work_orders_bp.route("/<int:wo_id>/edit", methods=["GET", "POST"])
@login_required
def edit(wo_id):
    if not current_user.has_role(Role.ADMIN, Role.MAINTENANCE_MANAGER):
        flash("Access denied.", "danger")
        return redirect(url_for("main.dashboard"))
    wo = WorkOrder.query.get_or_404(wo_id)
    assets = Asset.query.order_by(Asset.asset_name).all()
    technicians = User.query.filter_by(role=Role.TECHNICIAN, is_active=True).all()
    if request.method == "POST":
        title = request.form.get("title", wo.title).strip()
        asset_id = request.form.get("asset_id", type=int)
        priority = request.form.get("priority", wo.priority)
        status = request.form.get("status", wo.status)
        notes = request.form.get("notes", "").strip()
        if not title or len(title) > 256 or not asset_id or db.session.get(Asset, asset_id) is None:
            abort(400, description="Enter a valid work order title and asset.")
        if priority not in _VALID_PRIORITIES or status not in _VALID_STATUSES:
            abort(400, description="Select a valid work order priority and status.")
        if len(notes) > 10000:
            abort(400, description="Maintenance notes must be 10,000 characters or fewer.")
        scheduled_date = _scheduled_date(request.form.get("scheduled_date", ""))
        estimated_hours = _optional_hours(
            request.form.get("estimated_hours", ""),
            "Estimated hours",
        )
        actual_hours = _optional_hours(
            request.form.get("actual_hours", ""),
            "Actual hours",
        )
        wo.title = title
        wo.asset_id = asset_id
        wo.description = request.form.get("description", "").strip()
        wo.priority = priority
        wo.status = status
        wo.assigned_to_id = _assignee(request.form.get("assigned_to_id", ""))
        wo.scheduled_date = scheduled_date
        wo.estimated_hours = estimated_hours
        wo.notes = notes
        wo.actual_hours = actual_hours
        if status == WorkOrderStatus.COMPLETED and not wo.completed_date:
            wo.completed_date = datetime.now(timezone.utc)
        elif status != WorkOrderStatus.COMPLETED:
            wo.completed_date = None
        db.session.commit()
        flash("Work order updated.", "success")
        return redirect(url_for("work_orders.detail", wo_id=wo.id))
    return render_template("work_orders/form.html", wo=wo, assets=assets,
                           technicians=technicians, priorities=WorkOrderPriority.__dict__,
                           statuses=WorkOrderStatus.__dict__)


@work_orders_bp.route("/<int:wo_id>/progress", methods=["POST"])
@login_required
def update_progress(wo_id):
    if current_user.role != Role.TECHNICIAN:
        abort(403)

    wo = WorkOrder.query.filter_by(
        id=wo_id,
        assigned_to_id=current_user.id,
    ).first_or_404()

    try:
        validate_csrf(request.form.get("csrf_token"))
    except ValidationError:
        abort(400, description="Invalid or missing CSRF token.")

    allowed_transitions = {
        WorkOrderStatus.OPEN: {
            WorkOrderStatus.OPEN,
            WorkOrderStatus.IN_PROGRESS,
        },
        WorkOrderStatus.IN_PROGRESS: {
            WorkOrderStatus.IN_PROGRESS,
            WorkOrderStatus.COMPLETED,
        },
        WorkOrderStatus.COMPLETED: {WorkOrderStatus.COMPLETED},
    }
    allowed_statuses = allowed_transitions.get(wo.status, {wo.status})
    status = request.form.get("status", "")
    if status not in allowed_statuses:
        abort(400, description="Invalid work order status transition.")

    notes = request.form.get("notes", "")
    if len(notes) > 10000:
        abort(400, description="Maintenance notes must be 10,000 characters or fewer.")

    actual_hours_raw = request.form.get("actual_hours", "").strip()
    if actual_hours_raw:
        try:
            actual_hours = float(actual_hours_raw)
        except (TypeError, ValueError, OverflowError):
            abort(400, description="Actual working hours must be a non-negative number.")
        if not math.isfinite(actual_hours) or actual_hours < 0:
            abort(400, description="Actual working hours must be a non-negative number.")
    else:
        actual_hours = None

    wo.status = status
    wo.notes = notes.strip()
    wo.actual_hours = actual_hours
    if status == WorkOrderStatus.COMPLETED and wo.completed_date is None:
        wo.completed_date = datetime.now(timezone.utc)

    db.session.commit()
    flash("Work order progress updated.", "success")
    return redirect(url_for("work_orders.detail", wo_id=wo.id))
