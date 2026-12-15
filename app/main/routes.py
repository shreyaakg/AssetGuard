from flask import Blueprint, render_template
from flask_login import login_required, current_user
from app import db
from app.models.asset import Asset, AssetStatus
from app.models.alert import Alert, AlertStatus
from app.models.work_order import WorkOrder, WorkOrderStatus
from app.models.prediction import Prediction
from app.models.building import Building
from app.models.user import User, Role

main_bp = Blueprint("main", __name__)


@main_bp.route("/dashboard")
@login_required
def dashboard():
    role = current_user.role

    if role == Role.ADMIN:
        stats = {
            "total_users": User.query.count(),
            "total_buildings": Building.query.count(),
            "buildings": Building.query.count(),
            "total_assets": Asset.query.count(),
            "critical_assets": Asset.query.filter(
                Asset.operating_status.in_(["critical", "Critical"])
            ).count(),
            "open_alerts": Alert.query.filter_by(status=AlertStatus.OPEN).count(),
            "open_work_orders": WorkOrder.query.filter_by(status=WorkOrderStatus.OPEN).count(),
            "predictions": Prediction.query.count(),
        }
        recent_alerts = Alert.query.order_by(Alert.created_at.desc()).limit(5).all()
        recent_work_orders = WorkOrder.query.order_by(WorkOrder.created_at.desc()).limit(5).all()
        return render_template(
            "main/dashboard.html",
            stats=stats,
            recent_alerts=recent_alerts,
            recent_work_orders=recent_work_orders,
        )

    elif role == Role.MAINTENANCE_MANAGER:
        buildings = Building.query.order_by(Building.building_name).all()
        building_summary = []
        for b in buildings:
            total = b.assets.count()
            critical = b.assets.filter(
                Asset.operating_status.in_(["critical", "Critical"])
            ).count()
            building_summary.append({"building": b, "total": total, "critical": critical})
        stats = {
            "total_buildings": len(buildings),
            "total_assets": Asset.query.count(),
            "critical_assets": Asset.query.filter(
                Asset.operating_status.in_(["critical", "Critical"])
            ).count(),
            "open_alerts": Alert.query.filter_by(status=AlertStatus.OPEN).count(),
            "pending_work_orders": WorkOrder.query.filter(
                WorkOrder.status.in_([WorkOrderStatus.OPEN, WorkOrderStatus.IN_PROGRESS])
            ).count(),
        }
        recent_alerts = Alert.query.filter_by(status=AlertStatus.OPEN).order_by(
            Alert.created_at.desc()).limit(5).all()
        return render_template(
            "main/dashboard.html",
            stats=stats,
            building_summary=building_summary,
            recent_alerts=recent_alerts,
        )

    else:  # Technician
        assigned_wos = WorkOrder.query.filter_by(
            assigned_to_id=current_user.id
        ).order_by(WorkOrder.created_at.desc()).all()
        open_wos = [w for w in assigned_wos if w.status in (WorkOrderStatus.OPEN, WorkOrderStatus.IN_PROGRESS)]
        asset_ids = list({w.asset_id for w in assigned_wos})
        assigned_assets = Asset.query.filter(Asset.id.in_(asset_ids)).all() if asset_ids else []
        open_alerts = Alert.query.filter_by(status=AlertStatus.OPEN).order_by(
            Alert.created_at.desc()).limit(5).all()
        stats = {
            "assigned_assets": len(assigned_assets),
            "assigned_work_orders": len(assigned_wos),
            "pending_tasks": len(open_wos),
            "open_alerts": len(open_alerts),
        }
        return render_template(
            "main/dashboard.html",
            stats=stats,
            assigned_assets=assigned_assets,
            assigned_work_orders=assigned_wos[:5],
            open_alerts=open_alerts,
        )
