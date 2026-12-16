from datetime import datetime, timezone
from app import db


class DataSource:
    MANUAL = "manual"
    CSV = "csv"
    API = "api"
    SIMULATOR = "simulator"
    DEMO = "demo"
    ALL = [MANUAL, CSV, API, SIMULATOR, DEMO]


class Condition:
    NORMAL = "normal"
    WARNING = "warning"
    CRITICAL = "critical"
    ALL = [NORMAL, WARNING, CRITICAL]


class SensorReading(db.Model):
    __tablename__ = "sensor_readings"

    id = db.Column(db.Integer, primary_key=True)
    temperature = db.Column(db.Float)
    vibration = db.Column(db.Float)
    pressure = db.Column(db.Float)
    current = db.Column(db.Float)
    power_consumption = db.Column(db.Float)
    operating_hours = db.Column(db.Float)
    data_source = db.Column(db.String(32), default=DataSource.MANUAL, nullable=False)
    condition = db.Column(db.String(16), default=Condition.NORMAL, nullable=False)
    timestamp = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), index=True
    )

    asset_id = db.Column(db.Integer, db.ForeignKey("assets.id"), nullable=False)
    asset = db.relationship("Asset", back_populates="sensor_readings")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "asset_id": self.asset_id,
            "temperature": self.temperature,
            "vibration": self.vibration,
            "pressure": self.pressure,
            "current": self.current,
            "power_consumption": self.power_consumption,
            "operating_hours": self.operating_hours,
            "data_source": self.data_source,
            "condition": self.condition,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
        }

    def __repr__(self) -> str:
        return f"<SensorReading asset={self.asset_id} at={self.timestamp}>"


# Backward-compatible alias
Sensor = SensorReading
