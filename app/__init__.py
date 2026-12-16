import os
from flask import Flask, render_template, request
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.exceptions import HTTPException

from config import config

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
csrf = CSRFProtect()
login_manager.login_view = "auth.login"
login_manager.login_message_category = "info"


def create_app(config_name: str = None) -> Flask:
    """Application factory — creates and configures the Flask app."""
    if config_name is None:
        config_name = os.environ.get("FLASK_ENV", "default")

    flask_app = Flask(__name__, template_folder="templates", static_folder="static", instance_relative_config=True)
    os.makedirs(flask_app.instance_path, exist_ok=True)

    cfg = config.get(config_name, config["default"])
    cfg_instance = cfg()
    if config_name != "testing":
        secret_key = os.environ.get("SECRET_KEY", "").strip()
        if (
            len(secret_key) < 32
            or any(marker in secret_key.lower() for marker in ("change-this", "replace-with", "your-secret"))
        ):
            raise RuntimeError(
                "Set SECRET_KEY to a private random value of at least 32 characters."
            )
        cfg_instance.SECRET_KEY = secret_key
        for key_name in ("ADMIN_SETUP_KEY", "API_AUTH_TOKEN"):
            configured_value = os.environ.get(key_name, "").strip()
            if configured_value and (
                len(configured_value) < 32
                or "replace-with" in configured_value.lower()
            ):
                raise RuntimeError(
                    f"{key_name} must be a private random value of at least 32 characters."
                )
    flask_app.config.from_object(cfg_instance)
    flask_app.config["SQLALCHEMY_DATABASE_URI"] = cfg_instance.SQLALCHEMY_DATABASE_URI
    from app.sensors.validation import validate_sensor_ranges_configuration
    validate_sensor_ranges_configuration(flask_app.config.get("SENSOR_RANGES_JSON", ""))

    # Extensions
    db.init_app(flask_app)
    migrate.init_app(flask_app, db)
    login_manager.init_app(flask_app)
    csrf.init_app(flask_app)

    @flask_app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        flask_app.logger.info("Rejected request with invalid CSRF token: %s", error.description)
        return "Your session token expired or was invalid. Reload the page and retry.", 400

    @flask_app.errorhandler(HTTPException)
    def handle_http_error(error):
        if request.path.startswith(("/api/", "/sensors/api/", "/predictions/api/")):
            from app.api.responses import api_error

            return api_error(
                error.description or error.name,
                error.code or 500,
                error.name.lower().replace(" ", "_"),
            )
        return render_template(
            "shared/error.html",
            status_code=error.code or 500,
            error_name=error.name,
            message=error.description or "The request could not be completed.",
        ), error.code or 500

    # Register blueprints
    _register_blueprints(flask_app)
    from app.cli import register_cli
    register_cli(flask_app)

    # Import all models then create tables (safe — skips existing tables)
    with flask_app.app_context():
        import app.models.user       # noqa: F401
        import app.models.building   # noqa: F401
        import app.models.asset      # noqa: F401
        import app.models.sensor     # noqa: F401
        import app.models.alert      # noqa: F401
        import app.models.prediction # noqa: F401
        import app.models.work_order    # noqa: F401
        import app.models.maintenance  # noqa: F401
        db.create_all()

    return flask_app


def _register_blueprints(flask_app: Flask) -> None:
    from app.api.routes import api_bp
    from app.auth.routes import auth_bp
    from app.main.routes import main_bp
    from app.assets.routes import assets_bp
    from app.buildings.routes import buildings_bp
    from app.sensors.routes import sensors_bp
    from app.work_orders.routes import work_orders_bp
    from app.alerts.routes import alerts_bp
    from app.predictions.routes import predictions_bp
    from app.reports.routes import reports_bp
    from app.admin.routes import admin_bp
    from app.maintenance.routes import maintenance_bp
    from flask import redirect, url_for

    flask_app.register_blueprint(api_bp,         url_prefix="/api")
    flask_app.register_blueprint(auth_bp,        url_prefix="/auth")
    flask_app.register_blueprint(main_bp,        url_prefix="/main")
    flask_app.register_blueprint(assets_bp,      url_prefix="/assets")
    flask_app.register_blueprint(buildings_bp,   url_prefix="/buildings")
    flask_app.register_blueprint(sensors_bp,     url_prefix="/sensors")
    flask_app.register_blueprint(work_orders_bp, url_prefix="/work-orders")
    flask_app.register_blueprint(alerts_bp,      url_prefix="/alerts")
    flask_app.register_blueprint(predictions_bp, url_prefix="/predictions")
    flask_app.register_blueprint(reports_bp,     url_prefix="/reports")
    flask_app.register_blueprint(admin_bp,        url_prefix="/admin")
    flask_app.register_blueprint(maintenance_bp,  url_prefix="/maintenance")

    @flask_app.route("/")
    def index():
        return redirect(url_for("auth.login"))
