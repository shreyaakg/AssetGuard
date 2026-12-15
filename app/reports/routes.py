from io import BytesIO
from datetime import datetime, timezone
from flask import Blueprint, render_template, send_file, request
from flask_login import login_required
from app.models.asset import Asset, AssetStatus
from app.models.alert import Alert, AlertStatus
from app.models.work_order import WorkOrder, WorkOrderStatus
from app.models.prediction import Prediction
from app.models.maintenance import MaintenanceSchedule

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
    return render_template("reports/index.html")


@reports_bp.route("/summary/pdf")
@login_required
def summary_pdf():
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
