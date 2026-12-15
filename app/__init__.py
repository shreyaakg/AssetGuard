import os
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager

from config import config

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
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
    flask_app.config.from_object(cfg_instance)
    flask_app.config["SQLALCHEMY_DATABASE_URI"] = cfg_instance.SQLALCHEMY_DATABASE_URI

    # Extensions
    db.init_app(flask_app)
    migrate.init_app(flask_app, db)
    login_manager.init_app(flask_app)

    # Register blueprints
    _register_blueprints(flask_app)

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
