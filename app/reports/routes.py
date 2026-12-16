from io import BytesIO
from datetime import datetime, timezone
from html import escape
import math
from flask import Blueprint, abort, render_template, send_file, request
from flask_login import current_user, login_required
from app.auth.permissions import MANAGER_ROLES, assigned_asset_ids, require_asset_access
from app.models.user import Role
from app.models.asset import Asset, AssetStatus
from app.models.alert import Alert, AlertStatus
from app.models.work_order import WorkOrder, WorkOrderStatus
from app.models.prediction import Prediction
from app.models.maintenance import MaintenanceSchedule
from app.models.sensor import SensorReading

reports_bp = Blueprint("reports", __name__)


def _table_style(header_color="#1a56db"):
    from reportlab.lib import colors
    from reportlab.platypus import TableStyle
    return TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(header_color)),
        ("TEXTCOLOR",  (0, 0), (-1, 0), colors.white),
        ("FONTNAME",   (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f0f4f8")]),
        ("GRID",       (0, 0), (-1, -1), 0.5, colors.HexColor("#e5e7eb")),
        ("PADDING",    (0, 0), (-1, -1), 6),
        ("FONTSIZE",   (0, 0), (-1, -1), 9),
    ])


@reports_bp.route("/")
@login_required
def index():
    assets_query = Asset.query.order_by(Asset.asset_name)
    if current_user.role == Role.TECHNICIAN:
        assets_query = assets_query.filter(Asset.id.in_(assigned_asset_ids(current_user.id)))
    assets = assets_query.all()
    return render_template("reports/index.html", assets=assets)


@reports_bp.route("/summary/pdf")
@login_required
def summary_pdf():
    if current_user.role not in MANAGER_ROLES:
        abort(403)
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, topMargin=40, bottomMargin=40)
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph("AssetGuard — Summary Report", styles["Title"]))
    elements.append(Paragraph(f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
                               styles["Normal"]))
    elements.append(Spacer(1, 20))

    # Stats table
    stats = [
        ["Metric", "Count"],
        ["Total Assets",        Asset.query.count()],
        ["Critical Assets",     Asset.query.filter_by(operating_status=AssetStatus.CRITICAL).count()],
        ["Open Alerts",         Alert.query.filter_by(status=AlertStatus.OPEN).count()],
        ["Open Work Orders",    WorkOrder.query.filter_by(status=WorkOrderStatus.OPEN).count()],
        ["Total Predictions",   Prediction.query.count()],
    ]
    t = Table(stats, colWidths=[300, 100])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a56db")),
        ("TEXTCOLOR",  (0, 0), (-1, 0), colors.white),
        ("FONTNAME",   (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f0f4f8")]),
        ("GRID",       (0, 0), (-1, -1), 0.5, colors.HexColor("#e5e7eb")),
        ("PADDING",    (0, 0), (-1, -1), 8),
    ]))
    elements.append(t)
    elements.append(Spacer(1, 20))

    # Recent alerts
    elements.append(Paragraph("Recent Open Alerts", styles["Heading2"]))
    alerts = Alert.query.filter_by(status=AlertStatus.OPEN).order_by(Alert.created_at.desc()).limit(10).all()
    if alerts:
        rows = [["Title", "Severity", "Asset", "Created"]]
        for a in alerts:
            rows.append([a.title, a.severity, a.asset.asset_name,
                         a.created_at.strftime("%Y-%m-%d")])
        at = Table(rows, colWidths=[180, 70, 120, 80])
        at.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a56db")),
            ("TEXTCOLOR",  (0, 0), (-1, 0), colors.white),
            ("FONTNAME",   (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f0f4f8")]),
            ("GRID",       (0, 0), (-1, -1), 0.5, colors.HexColor("#e5e7eb")),
            ("PADDING",    (0, 0), (-1, -1), 6),
            ("FONTSIZE",   (0, 0), (-1, -1), 9),
        ]))
        elements.append(at)

    doc.build(elements)
    buf.seek(0)
    return send_file(buf, mimetype="application/pdf",
                     download_name="assetguard_summary.pdf", as_attachment=True)


def _report_paragraph(value, style):
    from reportlab.platypus import Paragraph

    text = escape(str(value)).replace("\n", "<br/>")
    text = text.encode("latin-1", "replace").decode("latin-1")
    return Paragraph(text, style)


def _report_table(rows, widths, header_color, styles):
    from reportlab.platypus import Table

    formatted = [
        [_report_paragraph(cell, styles["ReportTableHeader" if row_index == 0 else "ReportTableCell"])
         for cell in row]
        for row_index, row in enumerate(rows)
    ]
    table = Table(formatted, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(_table_style(header_color))
    table.setStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
    ])
    return table


def _display(value, empty="Not available"):
    return str(value) if value is not None and value != "" else empty


def _safe_number(value, minimum=0.0, maximum=None):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number) or number < minimum:
        return None
    if maximum is not None and number > maximum:
        return None
    return number


@reports_bp.route("/asset/pdf")
@login_required
def asset_pdf():
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer

    asset_id = request.args.get("asset_id", type=int)
    if asset_id is None:
        abort(400, description="Select an asset to generate its report.")
    asset = Asset.query.get_or_404(asset_id)
    require_asset_access(asset.id)

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, topMargin=36, bottomMargin=36,
        leftMargin=40, rightMargin=40,
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="ReportTableHeader",
        parent=styles["BodyText"],
        textColor=colors.white,
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=10,
    ))
    styles.add(ParagraphStyle(
        name="ReportTableCell",
        parent=styles["BodyText"],
        fontSize=8,
        leading=10,
    ))
    styles["BodyText"].leading = 12

    elements = [
        Paragraph("AssetGuard - Individual Asset Report", styles["Title"]),
        Paragraph(
            "Generated: " + datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            styles["Normal"],
        ),
        Spacer(1, 12),
    ]

    building_name = asset.building.building_name if asset.building else "Unassigned"
    asset_rows = [
        ["Asset name", _display(asset.asset_name)],
        ["Asset code", _display(asset.asset_code)],
        ["Asset type", _display(asset.asset_type)],
        ["Building", building_name],
        ["Current status", _display(asset.operating_status)],
    ]
    elements.append(Paragraph("Asset Details", styles["Heading2"]))
    elements.append(_report_table(
        [["Field", "Value"], *asset_rows],
        [125, 390], "#1a56db", styles,
    ))
    elements.append(Spacer(1, 12))

    latest_reading = SensorReading.query.filter_by(asset_id=asset.id).order_by(
        SensorReading.timestamp.desc(), SensorReading.id.desc()
    ).first()
    elements.append(Paragraph("Latest Sensor Readings", styles["Heading2"]))
    if latest_reading:
        timestamp = (
            latest_reading.timestamp.strftime("%Y-%m-%d %H:%M UTC")
            if latest_reading.timestamp
            else "Unknown"
        )
        sensor_rows = [
            ["Reading time", timestamp, "Source", _display(latest_reading.data_source)],
            ["Temperature (C)", _display(latest_reading.temperature), "Vibration", _display(latest_reading.vibration)],
            ["Pressure", _display(latest_reading.pressure), "Current (A)", _display(latest_reading.current)],
            ["Power consumption", _display(latest_reading.power_consumption), "Operating hours", _display(latest_reading.operating_hours)],
        ]
        elements.append(_report_table(
            [["Reading", "Value", "Reading", "Value"], *sensor_rows],
            [125, 130, 125, 135], "#1a56db", styles,
        ))
    else:
        elements.append(Paragraph("No sensor readings recorded for this asset.", styles["BodyText"]))
    elements.append(Spacer(1, 12))

    prediction = Prediction.query.filter_by(asset_id=asset.id).order_by(
        Prediction.predicted_at.desc(), Prediction.id.desc()
    ).first()
    elements.append(Paragraph("Latest ML Prediction", styles["Heading2"]))
    if prediction:
        features = prediction.input_features if isinstance(prediction.input_features, dict) else {}
        details = features.get("prediction", {})
        if not isinstance(details, dict):
            details = {}
        probability = _safe_number(details.get("failure_probability"), 0.0, 1.0)
        if probability is None and prediction.prediction_type == "failure_probability":
            probability = _safe_number(prediction.predicted_value, 0.0, 1.0)

        health_score = _safe_number(details.get("health_score"), 0.0, 100.0)
        if health_score is None and probability is not None:
            health_score = round((1.0 - probability) * 100)

        rul_days = _safe_number(details.get("estimated_rul_days"))
        recommendation = details.get("maintenance_recommendation")
        if rul_days is None and probability is not None:
            from app.ml.engine import estimate_rul

            rul = estimate_rul(probability, features)
            rul_days = rul["estimated_rul_days"]
            recommendation = recommendation or rul["maintenance_recommendation"]

        model_accuracy = _safe_number(details.get("test_accuracy"), 0.0, 1.0)
        accuracy_source = details.get("training_data_source")
        if model_accuracy is None:
            accuracy_display = "Not available"
        elif accuracy_source == "synthetic":
            accuracy_display = (
                f"{model_accuracy:.1%} - Synthetic holdout accuracy "
                "(not a real-world performance measure)"
            )
        else:
            accuracy_display = f"{model_accuracy:.1%}"

        prediction_rows = [
            ["Health score", f"{health_score}/100" if health_score is not None else "Not available"],
            ["Estimated failure probability", f"{probability:.1%}" if probability is not None else "Not available"],
            ["Model accuracy", accuracy_display],
            ["Estimated RUL", f"{rul_days:.1f} days (heuristic estimate)" if rul_days is not None else "Not estimated - insufficient data"],
            ["Prediction explanation", _display(details.get("explanation"))],
            ["Maintenance recommendation", _display(recommendation, "No recommendation available.")],
        ]
        elements.append(_report_table(
            [["Measure", "Result"], *prediction_rows],
            [155, 360], "#1a56db", styles,
        ))
        if rul_days is not None:
            elements.append(Paragraph(
                "RUL is a heuristic planning estimate, not a measured equipment lifetime.",
                styles["Italic"],
            ))
    else:
        elements.append(Paragraph("No ML prediction has been recorded for this asset.", styles["BodyText"]))
    elements.append(Spacer(1, 12))

    alerts = Alert.query.filter_by(asset_id=asset.id).order_by(
        Alert.created_at.desc(), Alert.id.desc()
    ).limit(10).all()
    elements.append(Paragraph("Recent Alerts", styles["Heading2"]))
    if alerts:
        alert_rows = [["Title", "Severity", "Status", "Occurrences", "Created"]]
        alert_rows.extend([
            [
                _display(alert.title),
                _display(alert.severity),
                _display(alert.status),
                str(alert.occurrence_count),
                alert.created_at.strftime("%Y-%m-%d") if alert.created_at else "Unknown",
            ]
            for alert in alerts
        ])
        elements.append(_report_table(alert_rows, [175, 70, 80, 65, 110], "#1a56db", styles))
    else:
        elements.append(Paragraph("No alerts recorded for this asset.", styles["BodyText"]))
    elements.append(Spacer(1, 12))

    work_orders = WorkOrder.query.filter_by(asset_id=asset.id).order_by(
        WorkOrder.created_at.desc(), WorkOrder.id.desc()
    ).limit(10).all()
    elements.append(Paragraph("Recent Work Orders and History", styles["Heading2"]))
    if work_orders:
        order_rows = [["Work order", "Priority", "Status", "Scheduled", "Completed"]]
        order_rows.extend([
            [
                _display(order.title),
                _display(order.priority),
                _display(order.status),
                order.scheduled_date.strftime("%Y-%m-%d") if order.scheduled_date else "Not set",
                order.completed_date.strftime("%Y-%m-%d") if order.completed_date else "Not completed",
            ]
            for order in work_orders
        ])
        elements.append(_report_table(order_rows, [165, 75, 85, 95, 95], "#1a56db", styles))
    else:
        elements.append(Paragraph("No work orders recorded for this asset.", styles["BodyText"]))
    elements.append(Spacer(1, 12))

    schedules = MaintenanceSchedule.query.filter_by(asset_id=asset.id).order_by(
        MaintenanceSchedule.next_due.asc(), MaintenanceSchedule.id.asc()
    ).all()
    elements.append(Paragraph("Maintenance Schedule and History", styles["Heading2"]))
    if schedules:
        schedule_rows = [["Schedule", "Frequency", "Status", "Next due", "Last performed"]]
        schedule_rows.extend([
            [
                _display(schedule.title),
                _display(schedule.frequency),
                "Active" if schedule.is_active else "Inactive",
                schedule.next_due.strftime("%Y-%m-%d") if schedule.next_due else "Not set",
                schedule.last_performed.strftime("%Y-%m-%d") if schedule.last_performed else "No history",
            ]
            for schedule in schedules
        ])
        elements.append(_report_table(schedule_rows, [170, 85, 65, 95, 100], "#1a56db", styles))
    else:
        elements.append(Paragraph("No maintenance schedules or recorded schedule history.", styles["BodyText"]))

    doc.build(elements)
    buf.seek(0)
    filename = f"assetguard_asset_{asset.asset_code}.pdf"
    return send_file(
        buf,
        mimetype="application/pdf",
        download_name=filename,
        as_attachment=True,
    )
