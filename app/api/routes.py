from datetime import datetime, timezone
from flask import Blueprint
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from flask import current_app
from app import db
from app.api.responses import api_error, api_success

api_bp = Blueprint("api", __name__)


@api_bp.route("/health", methods=["GET"])
def health_check():
    """Health-check endpoint — verifies app and database connectivity."""
    db_status = "ok"
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        current_app.logger.exception("Health check database query failed")
        db_status = "unavailable"

    status_code = 200 if db_status == "ok" else 503
    data = {
        "status": "ok" if db_status == "ok" else "degraded",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": "1.0.0",
        "services": {"database": db_status},
    }
    if status_code != 200:
        return api_error(
            "The database service is unavailable.",
            status_code,
            "service_unavailable",
            data=data,
            **data,
        )
    return api_success(data, status_code, **data)
