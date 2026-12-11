from datetime import datetime, timezone
from flask import Blueprint, jsonify
from sqlalchemy import text
from app import db

api_bp = Blueprint("api", __name__)


@api_bp.route("/health", methods=["GET"])
def health_check():
    """Health-check endpoint — verifies app and database connectivity."""
    db_status = "ok"
    try:
        db.session.execute(text("SELECT 1"))
    except Exception as exc:
        db_status = f"error: {exc}"

    status_code = 200 if db_status == "ok" else 503
    return (
        jsonify(
            {
                "status": "ok" if db_status == "ok" else "degraded",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "version": "1.0.0",
                "services": {
                    "database": db_status,
                },
            }
        ),
        status_code,
    )
