from datetime import datetime, timezone
from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from app import db
from app.models.alert import Alert, AlertStatus, AlertSeverity
from app.models.asset import Asset

alerts_bp = Blueprint("alerts", __name__)


@alerts_bp.route("/")
@login_required
def index():
    page = request.args.get("page", 1, type=int)
    status_filter = request.args.get("status", "")
    q = Alert.query
    if status_filter:
        q = q.filter_by(status=status_filter)
    alerts = q.order_by(Alert.created_at.desc()).paginate(page=page, per_page=20, error_out=False)
    return render_template("alerts/index.html", alerts=alerts, status_filter=status_filter,
                           statuses=[AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED, AlertStatus.RESOLVED])


@alerts_bp.route("/<int:alert_id>")
@login_required
def detail(alert_id):
    alert = Alert.query.get_or_404(alert_id)
    return render_template("alerts/detail.html", alert=alert)


@alerts_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    assets = Asset.query.order_by(Asset.asset_name).all()
    if request.method == "POST":
        asset_id = request.form.get("asset_id", type=int)
        title = request.form.get("title", "").strip()
        message = request.form.get("message", "").strip()
        if not asset_id or not title or not message:
            flash("Asset, title, and message are required.", "danger")
            return render_template("alerts/form.html", alert=None, assets=assets,
                                   severities=[AlertSeverity.LOW, AlertSeverity.MEDIUM,
                                               AlertSeverity.HIGH, AlertSeverity.CRITICAL])
        a = Alert(
            asset_id=asset_id,
            title=title,
            message=message,
            severity=request.form.get("severity", AlertSeverity.MEDIUM),
            status=AlertStatus.OPEN,
        )
        db.session.add(a)
        db.session.commit()
        flash("Alert created.", "success")
        return redirect(url_for("alerts.detail", alert_id=a.id))
    return render_template("alerts/form.html", alert=None, assets=assets,
                           severities=[AlertSeverity.LOW, AlertSeverity.MEDIUM,
                                       AlertSeverity.HIGH, AlertSeverity.CRITICAL])


@alerts_bp.route("/<int:alert_id>/acknowledge", methods=["POST"])
@login_required
def acknowledge(alert_id):
    alert = Alert.query.get_or_404(alert_id)
    alert.status = AlertStatus.ACKNOWLEDGED
    alert.acknowledged_at = datetime.now(timezone.utc)
    alert.acknowledged_by_id = current_user.id
    db.session.commit()
    flash("Alert acknowledged.", "success")
    return redirect(url_for("alerts.detail", alert_id=alert.id))


@alerts_bp.route("/<int:alert_id>/resolve", methods=["POST"])
@login_required
def resolve(alert_id):
    alert = Alert.query.get_or_404(alert_id)
    alert.status = AlertStatus.RESOLVED
    alert.resolved_at = datetime.now(timezone.utc)
    db.session.commit()
    flash("Alert resolved.", "success")
    return redirect(url_for("alerts.detail", alert_id=alert.id))
