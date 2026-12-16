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
        sched_raw = request.form.get("scheduled_date", "")
        sched_date = None
        if sched_raw:
            try:
                sched_date = datetime.fromisoformat(sched_raw)
            except ValueError:
                pass
        wo = WorkOrder(
            title=title,
            description=request.form.get("description", "").strip(),
            asset_id=asset_id,
            priority=request.form.get("priority", WorkOrderPriority.MEDIUM),
            status=WorkOrderStatus.OPEN,
            assigned_to_id=request.form.get("assigned_to_id", type=int) or None,
            created_by_id=current_user.id,
            scheduled_date=sched_date,
            estimated_hours=request.form.get("estimated_hours", type=float),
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
        wo.title = request.form.get("title", wo.title).strip()
        wo.description = request.form.get("description", "").strip()
        wo.priority = request.form.get("priority", wo.priority)
        wo.status = request.form.get("status", wo.status)
        wo.assigned_to_id = request.form.get("assigned_to_id", type=int) or None
        wo.notes = request.form.get("notes", "").strip()
        wo.actual_hours = request.form.get("actual_hours", type=float)
        if wo.status == WorkOrderStatus.COMPLETED and not wo.completed_date:
            wo.completed_date = datetime.now(timezone.utc)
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
