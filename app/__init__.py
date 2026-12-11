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

    app = Flask(__name__, template_folder="templates", static_folder="static", instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)

    cfg = config.get(config_name, config["default"])
    # Instantiate config so @property works
    cfg_instance = cfg()
    app.config.from_object(cfg_instance)
    # Manually set the URI because SQLAlchemy reads from app.config dict
    app.config["SQLALCHEMY_DATABASE_URI"] = cfg_instance.SQLALCHEMY_DATABASE_URI

    # Extensions
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)

    # Register blueprints
    _register_blueprints(app)

    return app


def _register_blueprints(app: Flask) -> None:
    from app.api.routes import api_bp
    from app.auth.routes import auth_bp

    app.register_blueprint(api_bp, url_prefix="/api")
    app.register_blueprint(auth_bp, url_prefix="/auth")
