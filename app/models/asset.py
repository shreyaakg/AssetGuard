from datetime import datetime, timezone
from app import db


class AssetType:
    CHILLER = "Chiller"
    PUMP = "Pump"
    GENERATOR = "Generator"
    AHU = "AHU"
    ELEVATOR = "Elevator"

    ALL = [CHILLER, PUMP, GENERATOR, AHU, ELEVATOR]


class AssetStatus:
    HEALTHY = "healthy"
    WARNING = "warning"
    CRITICAL = "critical"
    OPERATIONAL = "operational"   # legacy alias
    DEGRADED = "degraded"         # legacy alias
    OFFLINE = "offline"
    UNDER_MAINTENANCE = "under_maintenance"

    ALL = [HEALTHY, WARNING, CRITICAL, OFFLINE, UNDER_MAINTENANCE]


class Asset(db.Model):
    __tablename__ = "assets"

    id = db.Column(db.Integer, primary_key=True)
    asset_name = db.Column(db.String(128), nullable=False)
    asset_code = db.Column(db.String(64), unique=True, nullable=False, index=True)
    asset_type = db.Column(db.String(64), nullable=False)
    asset_location = db.Column(db.String(256))
    manufacturer = db.Column(db.String(128))
    model_number = db.Column(db.String(128))
    installation_date = db.Column(db.Date)
    operating_status = db.Column(db.String(32), default=AssetStatus.HEALTHY, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    building_id = db.Column(db.Integer, db.ForeignKey("buildings.id"), nullable=True)

    # Relationships
    building = db.relationship("Building", back_populates="assets")
    sensor_readings = db.relationship("SensorReading", back_populates="asset", lazy="dynamic")
    work_orders = db.relationship("WorkOrder", back_populates="asset", lazy="dynamic")
    alerts = db.relationship("Alert", back_populates="asset", lazy="dynamic")
    predictions = db.relationship("Prediction", back_populates="asset", lazy="dynamic")
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "asset_name": self.asset_name,
            "asset_code": self.asset_code,
            "asset_type": self.asset_type,
            "manufacturer": self.manufacturer,
            "model_number": self.model_number,
            "installation_date": self.installation_date.isoformat() if self.installation_date else None,
            "operating_status": self.operating_status,
            "building_id": self.building_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self) -> str:
        return f"<Asset {self.asset_code} — {self.asset_name}>"
