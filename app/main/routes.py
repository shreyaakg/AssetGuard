from flask import Blueprint, render_template
from flask_login import login_required, current_user
from app import db
from app.models.asset import Asset, AssetStatus
from app.models.alert import Alert, AlertStatus
from app.models.work_order import WorkOrder, WorkOrderStatus
from app.models.prediction import Prediction
from app.models.building import Building

main_bp = Blueprint("main", __name__)


@main_bp.route("/dashboard")
@login_required
def dashboard():
    stats = {
        "total_assets": Asset.query.count(),
        "critical_assets": Asset.query.filter_by(operating_status=AssetStatus.CRITICAL).count(),
        "open_alerts": Alert.query.filter_by(status=AlertStatus.OPEN).count(),
        "open_work_orders": WorkOrder.query.filter_by(status=WorkOrderStatus.OPEN).count(),
        "buildings": Building.query.count(),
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
