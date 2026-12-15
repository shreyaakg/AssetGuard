from datetime import datetime, timezone
from app import db


class SensorReading(db.Model):
    __tablename__ = "sensor_readings"

    id = db.Column(db.Integer, primary_key=True)
    temperature = db.Column(db.Float)
    vibration = db.Column(db.Float)
    pressure = db.Column(db.Float)
    current = db.Column(db.Float)
    timestamp = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), index=True
    )

    asset_id = db.Column(db.Integer, db.ForeignKey("assets.id"), nullable=False)

    asset = db.relationship("Asset", back_populates="sensor_readings")

    def __repr__(self) -> str:
        return f"<SensorReading asset={self.asset_id} at={self.timestamp}>"


# Backward-compatible alias
Sensor = SensorReading
