from datetime import datetime, timezone
from app import db


class AssetStatus:
    OPERATIONAL = "operational"
    DEGRADED = "degraded"
    CRITICAL = "critical"
    OFFLINE = "offline"
    UNDER_MAINTENANCE = "under_maintenance"

    ALL = [OPERATIONAL, DEGRADED, CRITICAL, OFFLINE, UNDER_MAINTENANCE]


class Asset(db.Model):
    __tablename__ = "assets"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(128), nullable=False)
    asset_tag = db.Column(db.String(64), unique=True, nullable=False, index=True)
    asset_type = db.Column(db.String(64), nullable=False)  # e.g. pump, motor, HVAC
    manufacturer = db.Column(db.String(128))
    model_number = db.Column(db.String(128))
    serial_number = db.Column(db.String(128), unique=True)
    installation_date = db.Column(db.Date)
    status = db.Column(db.String(32), default=AssetStatus.OPERATIONAL, nullable=False)
    location_detail = db.Column(db.String(256))  # room / floor within building
    health_score = db.Column(db.Float, default=100.0)  # 0–100
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    building_id = db.Column(db.Integer, db.ForeignKey("buildings.id"), nullable=True)

    # Relationships
    building = db.relationship("Building", back_populates="assets")
    sensors = db.relationship("Sensor", back_populates="asset", lazy="dynamic")
    work_orders = db.relationship("WorkOrder", back_populates="asset", lazy="dynamic")
    alerts = db.relationship("Alert", back_populates="asset", lazy="dynamic")
    predictions = db.relationship("Prediction", back_populates="asset", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<Asset {self.asset_tag} — {self.name}>"
