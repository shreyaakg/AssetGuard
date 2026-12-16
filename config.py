import os
import secrets
from dotenv import load_dotenv

load_dotenv()


class BaseConfig:
    SECRET_KEY = None
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "connect_args": {"check_same_thread": False},
    }
    ITEMS_PER_PAGE = int(os.environ.get("ITEMS_PER_PAGE", 20))
    MODEL_DIR = os.environ.get("MODEL_DIR", "app/ml/models")
    ADMIN_SETUP_KEY = os.environ.get("ADMIN_SETUP_KEY")
    API_AUTH_TOKEN = os.environ.get("API_AUTH_TOKEN")
    SENSOR_RANGES_JSON = os.environ.get("SENSOR_RANGES_JSON", "")
    WTF_CSRF_ENABLED = True

    @property
    def SQLALCHEMY_DATABASE_URI(self):
        return os.environ.get("DATABASE_URL", "sqlite:///assetguard.db")


class DevelopmentConfig(BaseConfig):
    DEBUG = True


class TestingConfig(BaseConfig):
    TESTING = True
    SECRET_KEY = secrets.token_hex(32)
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False


class ProductionConfig(BaseConfig):
    DEBUG = False


config = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
    "default": DevelopmentConfig,
}
