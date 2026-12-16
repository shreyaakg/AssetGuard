from flask import Blueprint, render_template
from flask_login import login_required, current_user
from app.models.asset import Asset, AssetStatus
from app.models.alert import Alert, AlertStatus
from app.models.work_order import WorkOrder, WorkOrderStatus
from app.models.prediction import Prediction
from app.models.building import Building
from app.models.user import User, Role

main_bp = Blueprint("main", __name__)


def _dashboard_health_data():
    buildings = Building.query.order_by(Building.building_name).all()
    assets = Asset.query.all()
    building_rows = {
        building.id: {
            "building": building,
            "total": 0,
            "healthy": 0,
            "warning": 0,
            "critical": 0,
        }
        for building in buildings
    }
    counts = {"healthy": 0, "warning": 0, "critical": 0}
    status_groups = {
        "healthy": {"healthy", "operational"},
        "warning": {"warning", "degraded"},
        "critical": {"critical"},
    }

    for asset in assets:
        status = (asset.operating_status or "").strip().lower()
        category = next(
            (name for name, statuses in status_groups.items() if status in statuses),
            None,
        )
        if category is not None:
            counts[category] += 1
        row = building_rows.get(asset.building_id)
        if row is not None:
            row["total"] += 1
            if category is not None:
                row[category] += 1

    health_history = []
    predictions = Prediction.query.order_by(
        Prediction.predicted_at.desc(), Prediction.id.desc()
    ).limit(50).all()
    for prediction in predictions:
        features = prediction.input_features
        details = features.get("prediction", {}) if isinstance(features, dict) else {}
        score = details.get("health_score") if isinstance(details, dict) else None
        if score is None and prediction.prediction_type == "failure_probability":
            if prediction.predicted_value is not None:
                score = (1.0 - prediction.predicted_value) * 100.0
        try:
            score = float(score)
        except (TypeError, ValueError, OverflowError):
            continue
        if not 0 <= score <= 100:
            continue
        asset_name = prediction.asset.asset_name if prediction.asset else "Asset"
        predicted_at = (
            prediction.predicted_at.strftime("%Y-%m-%d %H:%M")
            if prediction.predicted_at
            else "Unknown date"
        )
        health_history.append({
            "label": f"{asset_name} · {predicted_at}",
            "score": round(score, 1),
        })
        if len(health_history) == 12:
            break
    health_history.reverse()

    building_summary = list(building_rows.values())
    chart_data = {
        "status_labels": ["Healthy", "Warning", "Critical"],
        "status_values": [
            counts["healthy"], counts["warning"], counts["critical"]
        ],
        "building_labels": [
            row["building"].building_name for row in building_summary
        ],
        "building_healthy": [row["healthy"] for row in building_summary],
        "building_warning": [row["warning"] for row in building_summary],
        "building_critical": [row["critical"] for row in building_summary],
        "prediction_labels": [item["label"] for item in health_history],
        "prediction_scores": [item["score"] for item in health_history],
    }
    return building_summary, chart_data


@main_bp.route("/dashboard")
@login_required
def dashboard():
    role = current_user.role
    building_summary = None
    chart_data = None

    if role in (Role.ADMIN, Role.MAINTENANCE_MANAGER):
        building_summary, chart_data = _dashboard_health_data()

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
            building_summary=building_summary,
            chart_data=chart_data,
        )

    elif role == Role.MAINTENANCE_MANAGER:
        buildings = Building.query.order_by(Building.building_name).all()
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
            chart_data=chart_data,
        )

    else:  # Technician
        assigned_wos = WorkOrder.query.filter_by(
            assigned_to_id=current_user.id
        ).order_by(WorkOrder.created_at.desc()).all()
        open_wos = [w for w in assigned_wos if w.status in (WorkOrderStatus.OPEN, WorkOrderStatus.IN_PROGRESS)]
        asset_ids = list({w.asset_id for w in assigned_wos})
        assigned_assets = (
            Asset.query.filter(Asset.id.in_(asset_ids))
            .order_by(Asset.asset_name)
            .all()
            if asset_ids else []
        )
        active_alert_query = Alert.query.filter(
            Alert.asset_id.in_(asset_ids),
            Alert.status.in_([AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED]),
        ) if asset_ids else Alert.query.filter(False)
        recent_alerts = active_alert_query.order_by(
            Alert.created_at.desc(), Alert.id.desc()
        ).limit(5).all()
        stats = {
            "assigned_assets": len(assigned_assets),
            "total_assets": len(assigned_assets),
            "critical_assets": sum(
                (asset.operating_status or "").strip().lower() == AssetStatus.CRITICAL
                for asset in assigned_assets
            ),
            "assigned_work_orders": len(assigned_wos),
            "pending_tasks": len(open_wos),
            "active_alerts": active_alert_query.count(),
        }
        return render_template(
            "main/dashboard.html",
            stats=stats,
            assigned_assets=assigned_assets,
            assigned_work_orders=assigned_wos[:5],
            recent_alerts=recent_alerts,
        )
